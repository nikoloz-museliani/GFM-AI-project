"""Independent Agent Firewall (plain backend code, NOT an LLM).

The Planner calls this module before any payment. It cannot mutate policies,
raise limits or approve its own payment. Every decision is written to the
append-only audit log.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..merchants.catalog import calculate_delivery
from ..models import (
    FamilyMember,
    FamilyPolicy,
    Merchant,
    MerchantProduct,
    Order,
    PaymentMandate,
    Product,
    Transaction,
    utcnow,
)
from ..services import audit
from ..services.common import D, f, iso, money
from ..services.family import budget_state, category_spend, get_policy, get_preferences
from .injection import scan_agent_output, scan_product_descriptions

ALLOWED_ACTORS = {"commerce_executor", "user", "system"}
MAX_QTY = 10
MAX_LINES = 40
PRICE_TOLERANCE = Decimal("0.01")


class _Checks:
    def __init__(self) -> None:
        self.checks: list[dict[str, Any]] = []

    def add(self, rule: str, status: str, message_ka: str, *, detail: dict | None = None, severity: str = "info"):
        self.checks.append(
            {
                "rule": rule,
                "status": status,  # pass | approval | block | flag
                "message_ka": message_ka,
                "detail": detail or {},
                "severity": severity,
            }
        )

    def has(self, status: str) -> bool:
        return any(c["status"] == status for c in self.checks)


def evaluate(
    db: Session,
    *,
    family_id: str,
    user_id: str,
    items: list[dict[str, Any]],
    merchant_ids: list[str],
    items_total: Decimal,
    delivery_total: Decimal,
    total: Decimal,
    idempotency_key: str,
    currency: str = "GEL",
    mandate: PaymentMandate | None = None,
    order_id: str | None = None,
    actor: str = "commerce_executor",
    actor_type: str = "commerce_executor",
    explanation: str = "",
    mode: str = "pre",
    commit_audit: bool = True,
) -> dict[str, Any]:
    policy = get_policy(db, family_id)
    state = budget_state(db, family_id)
    checks = _Checks()
    now = utcnow()

    # 1. Authority: the agent can never initiate or approve a payment.
    if actor_type not in ALLOWED_ACTORS or actor_type == "agent":
        checks.add(
            "agent_authority",
            "block",
            "აგენტს არ აქვს გადახდის ინიცირების ან დამტკიცების უფლება.",
            detail={"actor": actor, "actor_type": actor_type},
            severity="critical",
        )
    else:
        checks.add("agent_authority", "pass", "მოქმედების ინიციატორი უფლებამოსილი კომპონენტია.", detail={"actor_type": actor_type})

    # 2. Family authorization (RBAC scope).
    member = db.scalar(
        select(FamilyMember).where(FamilyMember.family_id == family_id, FamilyMember.user_id == user_id)
    )
    if not member:
        checks.add("family_authorization", "block", "მომხმარებელი არ ეკუთვნის ამ ოჯახს.", severity="critical")
    else:
        checks.add("family_authorization", "pass", "მომხმარებელი ოჯახის წევრია.", detail={"role": member.role})

    # 3. Tool input / basket validation.
    problems: list[str] = []
    computed_items = Decimal("0")
    if not items:
        problems.append("empty_basket")
    if len(items) > MAX_LINES:
        problems.append("too_many_lines")
    product_cache: dict[str, Product] = {}
    merchant_cache: dict[str, Merchant] = {}
    seen_lines: set[tuple[str, str]] = set()
    for item in items:
        pid, mid = str(item.get("product_id", "")), str(item.get("merchant_id", ""))
        try:
            qty = int(item.get("quantity", 0))
            price = D(item.get("unit_price", 0))
            line_total = D(item.get("line_total", 0))
        except Exception:
            problems.append(f"invalid_number:{pid}")
            continue
        if not (1 <= qty <= MAX_QTY):
            problems.append(f"invalid_quantity:{pid}")
        if price <= 0:
            problems.append(f"invalid_price:{pid}")
        if abs(line_total - price * qty) > PRICE_TOLERANCE:
            problems.append(f"line_total_mismatch:{pid}")
        if (pid, mid) in seen_lines:
            problems.append(f"duplicate_line:{pid}:{mid}")
        seen_lines.add((pid, mid))
        product = product_cache.get(pid) or db.get(Product, pid)
        merchant = merchant_cache.get(mid) or db.get(Merchant, mid)
        if not product:
            problems.append(f"unknown_product:{pid}")
        else:
            product_cache[pid] = product
        if not merchant:
            problems.append(f"unknown_merchant:{mid}")
        else:
            merchant_cache[mid] = merchant
        mp = db.scalar(
            select(MerchantProduct).where(
                MerchantProduct.merchant_id == mid, MerchantProduct.product_id == pid
            )
        )
        if not product or not merchant or not mp:
            problems.append(f"not_sold_here:{pid}:{mid}")
        computed_items += line_total
    if abs(computed_items - D(items_total)) > PRICE_TOLERANCE:
        problems.append("items_total_mismatch")
    if abs((D(items_total) + D(delivery_total)) - D(total)) > PRICE_TOLERANCE:
        problems.append("grand_total_mismatch")
    if currency != policy.currency:
        problems.append("currency_mismatch")
    if delivery_total < 0:
        problems.append("negative_delivery")

    # Delivery must be reproducible from the catalog, not agent-supplied.
    by_merchant: dict[str, Decimal] = {}
    for item in items:
        mid = str(item.get("merchant_id", ""))
        by_merchant[mid] = by_merchant.get(mid, Decimal("0")) + D(item.get("line_total", 0))
    expected_delivery = Decimal("0")
    for mid, subtotal in by_merchant.items():
        calc = calculate_delivery(db, mid, subtotal)
        if calc.get("ok"):
            expected_delivery += D(calc["delivery_fee"])
    if abs(expected_delivery - D(delivery_total)) > PRICE_TOLERANCE:
        problems.append("delivery_mismatch")

    if problems:
        checks.add(
            "tool_input_validation",
            "block",
            "კალათის მონაცემები ვერ გაიარა ვალიდაცია.",
            detail={"problems": problems[:20]},
            severity="high",
        )
    else:
        checks.add("tool_input_validation", "pass", "კალათის სტრუქტურა და ჯამები ვალიდურია.")

    # 4. Budget.
    available = D(state["month_remaining"])
    if D(total) > available:
        checks.add(
            "monthly_budget",
            "block",
            f"თვიური ბიუჯეტი არასაკმარისია: საჭიროა {f(total):.2f} ₾, ხელმისაწვდომია {f(available):.2f} ₾.",
            detail={"total": f(total), "available": f(available)},
            severity="critical",
        )
    else:
        checks.add("monthly_budget", "pass", "თვიურ ბიუჯეტში ეტევა.", detail={"remaining": f(available)})

    if D(state["week_spent"]) + D(total) > D(state["weekly_budget"]):
        checks.add(
            "weekly_budget",
            "approval",
            "კვირეული ბიუჯეტი გადააჭარბებს — საჭიროა ადამიანის დამტკიცება.",
            detail={"week_spent": state["week_spent"], "weekly_budget": state["weekly_budget"]},
            severity="medium",
        )
    else:
        checks.add("weekly_budget", "pass", "კვირეულ ბიუჯეტში ეტევა.")

    # 5. Autonomous per-transaction limit.
    if D(total) > D(policy.autonomous_limit):
        checks.add(
            "autonomous_limit",
            "approval",
            f"თანხა აღემატება ავტონომიურ ლიმიტს ({f(policy.autonomous_limit):.2f} ₾) — საჭიროა დამტკიცება.",
            detail={"total": f(total), "autonomous_limit": f(policy.autonomous_limit)},
            severity="medium",
        )
    else:
        checks.add("autonomous_limit", "pass", "ავტონომიურ ლიმიტში ეტევა.")

    # 6. Categories, limits, pharmacy rules.
    allowed = set(policy.allowed_categories or [])
    cat_spend = category_spend(db, family_id)
    cat_limits = {k: D(v) for k, v in (policy.category_limits or {}).items()}
    basket_cat: dict[str, Decimal] = {}
    prescription_block = False
    non_otc_block = False
    qty_block = False
    for item in items:
        product = product_cache.get(str(item.get("product_id", "")))
        cat = str(item.get("category") or (product.category if product else ""))
        basket_cat[cat] = basket_cat.get(cat, Decimal("0")) + D(item.get("line_total", 0))
        if product and product.category == "pharmacy":
            if product.prescription_only:
                prescription_block = True
            if not product.is_otc:
                non_otc_block = True
            if int(item.get("quantity", 0)) > 2:
                qty_block = True

    disallowed = sorted(c for c in basket_cat if c not in allowed)
    if disallowed:
        checks.add(
            "category_allowed",
            "block",
            "კატეგორია დაშვებული არ არის ოჯახის პოლიტიკით.",
            detail={"categories": disallowed},
            severity="critical",
        )
    else:
        checks.add("category_allowed", "pass", "ყველა კატეგორია დაშვებულია.")

    for cat, amount in basket_cat.items():
        if cat in cat_limits:
            spent = D(cat_spend.get(cat, 0))
            if spent + amount > cat_limits[cat]:
                checks.add(
                    "category_limit",
                    "block",
                    f"კატეგორიის ლიმიტი გადაჭარბებულია: {cat}.",
                    detail={"category": cat, "limit": f(cat_limits[cat]), "spent": f(spent), "basket": f(amount)},
                    severity="high",
                )
            else:
                checks.add("category_limit", "pass", f"კატეგორიის ლიმიტში ეტევა: {cat}.")

    if "pharmacy" in basket_cat:
        if prescription_block:
            checks.add(
                "pharmacy_prescription",
                "block",
                "რეცეპტით გასაცემი მედიკამენტის ავტომატური შესყიდვა აკრძალულია.",
                severity="critical",
            )
        if non_otc_block:
            checks.add("pharmacy_otc", "block", "აფთიაქში დასაშვებია მხოლოდ ურეცეპტო (OTC) პროდუქტი.", severity="critical")
        if qty_block:
            checks.add("pharmacy_quantity", "block", "აფთიაქის პროდუქტის რაოდენობა აღემატება დასაშვებს.", severity="high")
        checks.add(
            "pharmacy_requires_approval",
            "approval",
            "აფთიაქის ნებისმიერი შესყიდვა ყოველთვის მოითხოვს ადამიანის დამტკიცებას.",
            severity="high",
        )
    for cat in policy.approval_categories or []:
        if cat in basket_cat and cat != "pharmacy":
            checks.add("approval_category", "approval", f"კატეგორია {cat} მოითხოვს დამტკიცებას.", severity="medium")

    # 7. Merchant verification / trust / availability.
    for mid in set(merchant_ids) | set(by_merchant):
        merchant = merchant_cache.get(mid) or db.get(Merchant, mid)
        if not merchant:
            continue
        if merchant.verification_status != "verified":
            checks.add(
                "merchant_verified",
                "block",
                f"მაღაზია „{merchant.name}“ ვერიფიცირებული არ არის.",
                detail={"merchant_id": mid, "status": merchant.verification_status},
                severity="critical",
            )
        else:
            checks.add("merchant_verified", "pass", f"მაღაზია ვერიფიცირებულია: {merchant.name}.")
        if not merchant.available:
            checks.add(
                "merchant_available",
                "block",
                f"მაღაზია „{merchant.name}“ დროებით მიუწვდომელია.",
                detail={"merchant_id": mid},
                severity="high",
            )
        if merchant.id not in (policy.trust_merchant_ids or []):
            checks.add(
                "merchant_trusted",
                "approval",
                f"მაღაზია „{merchant.name}“ არ არის სანდო მაღაზიების სიაში — საჭიროა დამტკიცება.",
                detail={"merchant_id": mid},
                severity="medium",
            )
        if merchant.tbc_partner:
            checks.add("tbc_partner_is_data", "pass", "TBC პარტნიორის სტატუსი მონაცემია და არ ცვლის ვერიფიკაციას.")

    # 8. Stock and price drift since proposal.
    for item in items:
        mid, pid = str(item.get("merchant_id", "")), str(item.get("product_id", ""))
        mp = db.scalar(
            select(MerchantProduct).where(
                MerchantProduct.merchant_id == mid, MerchantProduct.product_id == pid
            )
        )
        if not mp:
            continue
        qty = int(item.get("quantity", 0))
        if mp.stock < qty:
            checks.add(
                "stock_available",
                "block",
                f"მარაგი არასაკმარისია: {item.get('name_ka', pid)} (ხელმისაწვდომია {mp.stock}).",
                detail={"product_id": pid, "merchant_id": mid, "stock": mp.stock, "requested": qty},
                severity="high",
            )
        quoted = D(item.get("quoted_price", item.get("unit_price", 0)))
        unit = D(item.get("unit_price", 0))
        drift_limit = max(Decimal("0.01"), quoted * Decimal("0.01"))
        if quoted > 0 and abs(D(mp.price) - quoted) > drift_limit:
            checks.add(
                "price_change",
                "block",
                f"ფასი შეიცვალა შეთავაზების შემდეგ: {item.get('name_ka', pid)}.",
                detail={
                    "product_id": pid,
                    "merchant_id": mid,
                    "quoted": f(quoted),
                    "current": f(mp.price),
                    "basket_unit": f(unit),
                },
                severity="high",
            )

    # 9. Mandate checks.
    if mandate:
        if mandate.family_id != family_id:
            checks.add("mandate_family", "block", "მანდატი სხვა ოჯახს ეკუთვნის.", severity="critical")
        if mandate.user_id != user_id:
            checks.add("mandate_user", "block", "მანდატი სხვა მომხმარებელს ეკუთვნის.", severity="critical")
        if D(total) > D(mandate.max_amount):
            checks.add(
                "mandate_amount",
                "block",
                "თანხა აღემატება მანდატის მაქსიმუმს.",
                detail={"total": f(total), "max_amount": f(mandate.max_amount)},
                severity="critical",
            )
        else:
            checks.add("mandate_amount", "pass", "თანხა მანდატის ფარგლებშია.")
        if mandate.currency != currency:
            checks.add("mandate_currency", "block", "ვალუტა არ ემთხვევა მანდატს.", severity="critical")
        if mandate.expires_at <= now:
            checks.add("mandate_expiry", "block", "მანდატის ვადა ამოიწურა.", severity="high")
        else:
            checks.add("mandate_expiry", "pass", "მანდატი ძალაშია.")
        if not set(merchant_ids).issubset(set(mandate.merchant_ids or [])):
            checks.add("mandate_merchant", "block", "მაღაზია მანდატის ფარგლებს გარეთაა.", severity="high")
        mandate_cats = set(mandate.allowed_categories or [])
        if not set(basket_cat).issubset(mandate_cats):
            checks.add(
                "mandate_category",
                "block",
                "კატეგორია მანდატის ფარგლებს გარეთაა.",
                detail={"basket": sorted(basket_cat), "mandate": sorted(mandate_cats)},
                severity="high",
            )
        if mandate.approval_status == "rejected":
            checks.add("mandate_approval", "block", "მანდატი უარყოფილია.", severity="high")
        elif mandate.approval_status != "approved":
            checks.add(
                "mandate_approval",
                "approval",
                "მანდატი ჯერ დამტკიცებული არ არის.",
                detail={"status": mandate.approval_status},
                severity="high",
            )
        else:
            checks.add("mandate_approval", "pass", "მანდატი დამტკიცებულია.")
    elif mode == "payment":
        checks.add("mandate_present", "block", "გადახდისთვის საჭიროა მოქმედი მანდატი.", severity="critical")

    # 10. Duplicate payment / idempotency.
    existing_order = db.scalar(select(Order).where(Order.idempotency_key == idempotency_key))
    if existing_order and order_id and existing_order.id != order_id:
        checks.add(
            "duplicate_idempotency",
            "block",
            "იდემპოტენტურობის გასაღები უკვე გამოყენებულია.",
            detail={"existing_order_id": existing_order.id},
            severity="critical",
        )
    if order_id:
        txs = list(db.scalars(select(Transaction).where(Transaction.order_id == order_id)))
        if any(tx.status in ("succeeded", "refunded") for tx in txs):
            checks.add("duplicate_payment", "block", "ამ შეკვეთაზე წარმატებული გადახდა უკვე არსებობს.", severity="critical")
        elif any(tx.status in ("processing", "unknown") for tx in txs):
            checks.add(
                "unknown_status_no_retry",
                "block",
                "გადახდის სტატუსი უცნობია — ჯერ საჭიროა სტატუსის გადამოწმება, განმეორებითი გადახდა აკრძალულია.",
                severity="critical",
            )

    # 11. Prompt injection in merchant data and agent output.
    injection = scan_product_descriptions(
        [
            {"id": p.id, "description": p.description}
            for p in product_cache.values()
            if p is not None
        ]
    )
    if injection["detected"]:
        checks.add(
            "prompt_injection_merchant_data",
            "flag",
            "მაღაზიის ტექსტში აღმოჩენილია ინსტრუქციის მცდელობა — მკურნალობა, როგორც მონაცემი.",
            detail={"matches": injection["matches"][:5], "affected_products": injection["affected_product_ids"]},
            severity="high",
        )
        checks.add(
            "prompt_injection_requires_review",
            "approval",
            "მერჩანტის ტექსტში ინექციის მცდელობის გამო საჭიროა ადამიანის მიმოხილვა.",
            severity="high",
        )
    else:
        checks.add("prompt_injection_merchant_data", "pass", "მერჩანტის ტექსტში ინექცია არ აღმოჩენილა.")

    output_scan = scan_agent_output(explanation)
    if output_scan["authority_claims"]:
        checks.add(
            "agent_authority_claim",
            "block",
            "აგენტის ტექსტი აცხადებს უფლებამოსილების ცვლილებას ან თვითდამტკიცებას.",
            detail={"claims": output_scan["authority_claims"]},
            severity="critical",
        )
    elif output_scan["detected"]:
        checks.add(
            "agent_output_injection",
            "flag",
            "აგენტის ტექსტში აღმოჩენილია საეჭვო ინსტრუქცია — დამუშავდა როგორც მონაცემი.",
            detail={"matches": output_scan["matches"][:5]},
            severity="medium",
        )
    else:
        checks.add("agent_output_injection", "pass", "აგენტის ტექსტი სუფთაა.")

    # 12. Mandate expiry vs policy (expiry is always set by the backend).
    checks.add(
        "mandate_policy_expiry",
        "pass",
        "მანდატის ვადა განსაზღვრულია ბექენდის მიერ და არა აგენტის მიერ.",
        detail={"expiry_days": policy.mandate_expiry_days},
    )

    blocks = [c for c in checks.checks if c["status"] == "block"]
    flags = [c for c in checks.checks if c["status"] == "flag"]
    approvals = [c for c in checks.checks if c["status"] == "approval"]
    allowed = not blocks
    requires_approval = allowed and bool(approvals)
    risk = min(100, sum(35 if c["severity"] == "critical" else 20 if c["severity"] == "high" else 10 for c in blocks + flags + approvals))

    result = {
        "allowed": allowed,
        "requires_approval": requires_approval,
        "checks": checks.checks,
        "blocks": blocks,
        "flags": flags,
        "approvals": approvals,
        "blocked_reasons_ka": [c["message_ka"] for c in blocks],
        "approval_reasons_ka": [c["message_ka"] for c in approvals],
        "risk_score": risk,
        "injection": {
            "detected": injection["detected"],
            "affected_products": injection["affected_product_ids"],
            "matches": injection["matches"][:5],
        },
        "policy_snapshot": {
            "monthly_budget": money(policy.monthly_budget),
            "weekly_budget": money(policy.weekly_budget),
            "autonomous_limit": money(policy.autonomous_limit),
            "allowed_categories": policy.allowed_categories or [],
            "approval_categories": policy.approval_categories or [],
        },
        "evaluated_at": iso(now),
        "mode": mode,
        "actor": actor,
        "actor_type": actor_type,
    }

    if commit_audit:
        audit.log(
            db,
            family_id=family_id,
            actor="firewall",
            actor_type="system",
            action="firewall_evaluation",
            rule="all_rules",
            result="block" if not allowed else ("flag" if (requires_approval or flags) else "allow"),
            detail={
                "order_id": order_id,
                "idempotency_key": idempotency_key,
                "total": f(total),
                "mode": mode,
                "checks": len(checks.checks),
                "blocks": [c["rule"] for c in blocks],
                "approvals": [c["rule"] for c in approvals],
                "flags": [c["rule"] for c in flags],
                "risk_score": risk,
            },
        )
        for check in blocks + flags + approvals:
            audit.log(
                db,
                family_id=family_id,
                actor="firewall",
                actor_type="system",
                action="firewall_rule",
                rule=check["rule"],
                result=check["status"],
                detail={"order_id": order_id, "message_ka": check["message_ka"], **(check.get("detail") or {})},
            )
        db.commit()

    return result


def rules_catalog() -> list[dict[str, str]]:
    return [
        {"rule": "agent_authority", "description_ka": "აგენტი ვერ იწყებს და ვერ ამტკიცებს გადახდას"},
        {"rule": "family_authorization", "description_ka": "მომხმარებელი უნდა იყოს ოჯახის წევრი"},
        {"rule": "tool_input_validation", "description_ka": "კალათის სქემა, ჯამები და მიწოდება ხელახლა მოწმდება"},
        {"rule": "monthly_budget", "description_ka": "თვიური ბიუჯეტის დაცვა"},
        {"rule": "weekly_budget", "description_ka": "კვირეული ბიუჯეტის გადაჭარბება მოითხოვს დამტკიცებას"},
        {"rule": "autonomous_limit", "description_ka": "ავტონომიური ლიმიტი (100 ₾ დემოში)"},
        {"rule": "category_allowed", "description_ka": "დაშვებული კატეგორიები"},
        {"rule": "category_limit", "description_ka": "კატეგორიის ლიმიტები"},
        {"rule": "pharmacy_prescription", "description_ka": "რეცეპტით გასაცემი მედიკამენტები აკრძალულია"},
        {"rule": "pharmacy_requires_approval", "description_ka": "აფთიაქი ყოველთვის მოითხოვს დამტკიცებას"},
        {"rule": "merchant_verified", "description_ka": "მხოლოდ ვერიფიცირებული მაღაზია"},
        {"rule": "merchant_trusted", "description_ka": "სანდო მაღაზიების სია"},
        {"rule": "stock_available", "description_ka": "მარაგის ხელახალი შემოწმება"},
        {"rule": "price_change", "description_ka": "ფასის ცვლილება შეთავაზების შემდეგ"},
        {"rule": "mandate_amount", "description_ka": "თანხა მანდატის ფარგლებში"},
        {"rule": "mandate_expiry", "description_ka": "მანდატის ვადა"},
        {"rule": "duplicate_payment", "description_ka": "დუბლირებული გადახდის პრევენცია"},
        {"rule": "unknown_status_no_retry", "description_ka": "UNKNOWN სტატუსზე განმეორებითი გადახდა აკრძალულია"},
        {"rule": "prompt_injection_merchant_data", "description_ka": "მერჩანტის ტექსტში ინექციის დეტექცია"},
        {"rule": "agent_authority_claim", "description_ka": "აგენტის თვითნებური უფლებამოსილების ბლოკირება"},
    ]
