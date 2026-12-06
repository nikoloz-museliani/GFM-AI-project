"""Basket Optimizer: compares verified merchants, respects brand preferences,
includes delivery cost and protects essentials. Prices are always recomputed
from the catalog, never taken from the agent or the user."""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    Basket,
    BasketItem,
    FamilyPolicy,
    FamilyPreference,
    Merchant,
    MerchantProduct,
    Product,
)
from ..services.common import D, money

MAX_QTY_PER_LINE = 10


def _offers_for_products(
    db: Session,
    product_ids: list[str],
    allowed_categories: list[str],
    excluded_merchants: list[str] | None = None,
) -> list[dict[str, Any]]:
    if not product_ids:
        return []
    excluded = set(excluded_merchants or [])
    rows = db.execute(
        select(MerchantProduct, Product, Merchant)
        .join(Product, Product.id == MerchantProduct.product_id)
        .join(Merchant, Merchant.id == MerchantProduct.merchant_id)
        .where(
            MerchantProduct.product_id.in_(product_ids),
            MerchantProduct.stock > 0,
            Product.prescription_only.is_(False),
            Merchant.verification_status == "verified",
            Merchant.available.is_(True),
        )
    ).all()
    offers = []
    for mp, product, merchant in rows:
        if product.category not in allowed_categories:
            continue
        if merchant.id in excluded:
            continue
        offers.append(
            {
                "product_id": product.id,
                "product": product,
                "merchant_id": merchant.id,
                "merchant": merchant,
                "price": money(mp.price),
                "stock": mp.stock,
                "brand": product.brand,
                "category": product.category,
                "size_label": product.size_label,
                "sku": mp.sku,
            }
        )
    return offers


def _candidate_products(
    db: Session,
    need: dict[str, Any],
    prefs: FamilyPreference,
    allowed_categories: list[str],
) -> list[Product]:
    product = db.get(Product, need["product_id"])
    if not product or product.prescription_only:
        return []
    if product.category not in allowed_categories:
        return []
    candidates = [product]
    if product.category in ("pharmacy", "baby") or need.get("source") in ("request", "category_request", "llm"):
        return candidates
    preferred = (prefs.preferred_brands or {}).get(product.category, []) if prefs else []
    if preferred and product.brand not in preferred:
        rows = db.scalars(
            select(Product).where(
                Product.category == product.category,
                Product.brand.in_(preferred),
                Product.prescription_only.is_(False),
            )
        ).all()
        same_size = [p for p in rows if p.size_label == product.size_label]
        candidates.extend((same_size or rows)[:2])
    return candidates


def _best_offer_per_need(
    db: Session,
    needs: list[dict[str, Any]],
    policy: FamilyPolicy,
    prefs: FamilyPreference,
    merchant_id: str | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    allowed = policy.allowed_categories or []
    items: list[dict[str, Any]] = []
    missing: list[str] = []
    for need in needs:
        candidates = _candidate_products(db, need, prefs, allowed)
        offers = _offers_for_products(
            db, [c.id for c in candidates], allowed
        )
        offers = [o for o in offers if o["merchant_id"] in (policy.trust_merchant_ids or [])]
        if merchant_id:
            offers = [o for o in offers if o["merchant_id"] == merchant_id]
        requested_qty = max(1, min(MAX_QTY_PER_LINE, int(need.get("quantity", 1))))
        offers = [o for o in offers if o["stock"] >= requested_qty or need.get("partial_allowed")]
        if not offers:
            missing.append(need["product_id"])
            continue
        preferred_brands = set((prefs.preferred_brands or {}).get(need.get("category", ""), []) or [])
        offers.sort(key=lambda o: o["price"])
        exact = [o for o in offers if o["product_id"] == need["product_id"]]
        chosen = exact[0] if exact else offers[0]
        if preferred_brands:
            pref_offers = [o for o in offers if o["brand"] in preferred_brands]
            if pref_offers and pref_offers[0]["price"] <= chosen["price"] * Decimal("1.15"):
                chosen = pref_offers[0]
        quantity = max(1, min(MAX_QTY_PER_LINE, int(need.get("quantity", 1))))
        quantity = min(quantity, chosen["stock"])
        line_total = money(chosen["price"] * quantity)
        reason = need.get("reason_ka", "")
        if chosen["brand"] in preferred_brands:
            reason += " · რჩეული ბრენდი"
        elif chosen["price"] == min(o["price"] for o in offers):
            reason += " · საუკეთესო ფასი"
        if chosen["product_id"] != need["product_id"]:
            reason += " · ბრენდის შეცვლა პოლიტიკით დაშვებულია"
        alternatives = sorted(
            [
                {
                    "merchant_id": o["merchant_id"],
                    "merchant_name": o["merchant"].name,
                    "product_id": o["product_id"],
                    "name_ka": o["product"].name_ka,
                    "brand": o["brand"],
                    "price": o["price"],
                    "stock": o["stock"],
                    "verification_status": o["merchant"].verification_status,
                }
                for o in offers
            ],
            key=lambda o: o["price"],
        )[:5]
        items.append(
            {
                "product_id": chosen["product_id"],
                "requested_product_id": need["product_id"],
                "merchant_id": chosen["merchant_id"],
                "name_ka": chosen["product"].name_ka,
                "name_en": chosen["product"].name_en,
                "category": chosen["category"],
                "brand": chosen["brand"],
                "size_label": chosen["size_label"],
                "quantity": quantity,
                "unit_price": chosen["price"],
                "quoted_price": chosen["price"],
                "line_total": line_total,
                "is_essential": bool(need.get("essential", True)),
                "preferred_brand": chosen["brand"] in preferred_brands,
                "reason_ka": reason,
                "alternatives": alternatives,
            }
        )
    return items, missing


def _delivery(db: Session, merchant_ids: list[str], subtotals: dict[str, Decimal]) -> tuple[Decimal, list[dict]]:
    total = Decimal("0")
    deliveries = []
    for mid in merchant_ids:
        merchant = db.get(Merchant, mid)
        if not merchant:
            continue
        subtotal = subtotals.get(mid, Decimal("0"))
        fee = Decimal("0") if subtotal >= merchant.free_delivery_threshold else money(merchant.delivery_fee)
        total += fee
        deliveries.append(
            {
                "merchant_id": mid,
                "merchant_name": merchant.name,
                "subtotal": money(subtotal),
                "delivery_fee": fee,
                "free_threshold": money(merchant.free_delivery_threshold),
                "eta_minutes": merchant.delivery_eta_minutes,
            }
        )
    return money(total), deliveries


def _totals(db: Session, items: list[dict[str, Any]]) -> dict[str, Any]:
    subtotals: dict[str, Decimal] = {}
    for item in items:
        subtotals[item["merchant_id"]] = subtotals.get(item["merchant_id"], Decimal("0")) + item["line_total"]
    merchant_ids = list(subtotals.keys())
    delivery_total, deliveries = _delivery(db, merchant_ids, subtotals)
    items_total = money(sum((i["line_total"] for i in items), Decimal("0")))
    return {
        "items_total": items_total,
        "delivery_total": delivery_total,
        "total": money(items_total + delivery_total),
        "merchant_ids": merchant_ids,
        "deliveries": deliveries,
    }


def _trim_to_budget(
    db: Session, items: list[dict[str, Any]], budget: Decimal | None
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if budget is None:
        return items, []
    totals = _totals(db, items)
    removed: list[dict[str, Any]] = []
    optional = sorted(
        [i for i in items if not i["is_essential"]], key=lambda i: i["line_total"], reverse=True
    )
    for item in optional:
        if totals["total"] <= budget:
            break
        items = [i for i in items if i is not item]
        removed.append(item)
        totals = _totals(db, items)
    return items, removed


def optimize(
    db: Session,
    *,
    family_id: str,
    policy: FamilyPolicy,
    prefs: FamilyPreference,
    intent: dict[str, Any],
) -> dict[str, Any]:
    needs = [n for n in intent.get("needs", []) if n.get("category") not in (intent.get("excluded_categories") or [])]
    if not needs:
        return {"ok": False, "error": "no_items", "explanation_ka": "ვერ იდენტიფიცირე პროდუქტები მოთხოვნაში."}

    budget = D(intent["budget"]) if intent.get("budget") is not None else money(policy.weekly_budget)

    partial = bool(intent.get("allow_partial"))
    if partial:
        needs = [{**n, "partial_allowed": n.get("category") not in ("pharmacy", "baby")} for n in needs]
    multi_items, multi_missing = _best_offer_per_need(db, needs, policy, prefs)
    multi_totals = _totals(db, multi_items)

    single_options: list[dict[str, Any]] = []
    verified_merchants = db.scalars(select(Merchant).where(Merchant.verification_status == "verified", Merchant.available.is_(True))).all()
    for merchant in verified_merchants:
        single_items, missing = _best_offer_per_need(db, needs, policy, prefs, merchant_id=merchant.id)
        if not single_items or (not partial and (missing or len(single_items) < len(needs))):
            continue
        totals = _totals(db, single_items)
        single_options.append(
            {
                "merchant_id": merchant.id,
                "merchant_name": merchant.name,
                "items": single_items,
                "items_total": totals["items_total"],
                "delivery_total": totals["delivery_total"],
                "total": totals["total"],
            }
        )
    single_options.sort(key=lambda o: o["total"])
    single_best = single_options[0] if single_options else None

    mode = "multi_merchant"
    chosen_items = multi_items
    chosen_totals = multi_totals
    if not intent.get("force_multi_merchant") and single_best and len({i["category"] for i in needs}) == 1:
        pass
    if not intent.get("force_multi_merchant") and single_best:
        if single_best["total"] <= multi_totals["total"] * Decimal("1.03"):
            mode = "single_merchant"
            chosen_items = single_best["items"]
            chosen_totals = {
                "items_total": single_best["items_total"],
                "delivery_total": single_best["delivery_total"],
                "total": single_best["total"],
                "merchant_ids": [single_best["merchant_id"]],
                "deliveries": [
                    d for d in multi_totals["deliveries"] if d["merchant_id"] == single_best["merchant_id"]
                ],
            }

    if partial:
        # Allocate one package per priority line before adding extra packages.
        # Every increment is checked with actual delivery charges.
        def fit(lines):
            selected = []
            for line in sorted(lines, key=lambda x: not x["is_essential"]):
                qty = line["quantity"] if line["category"] in ("pharmacy", "baby") else 1
                trial = {**line, "quantity": qty, "line_total": money(line["unit_price"] * qty)}
                if _totals(db, selected + [trial])["total"] <= budget:
                    selected.append(trial)
            for entry in selected:
                original = next(x for x in lines if x["requested_product_id"] == entry["requested_product_id"])
                while entry["quantity"] < original["quantity"]:
                    trial = {**entry, "quantity": entry["quantity"] + 1,
                             "line_total": money(entry["unit_price"] * (entry["quantity"] + 1))}
                    if _totals(db, [trial if x is entry else x for x in selected])["total"] > budget:
                        break
                    entry.update(trial)
            return selected

        candidates = [] if intent.get("one_merchant_only") else [fit(multi_items)]
        if not intent.get("force_multi_merchant") or intent.get("one_merchant_only"):
            candidates += [fit(o["items"]) for o in single_options]
        priority = {n["product_id"]: len(needs) - i for i, n in enumerate(needs)}
        def score(lines):
            return (sum(x["quantity"] for x in lines if x["is_essential"]), sum(priority.get(x["requested_product_id"], 0) for x in lines),
                    sum(x["quantity"] for x in lines), -_totals(db, lines)["total"])
        chosen_items = max(candidates, key=score, default=[])
        mode = "single_merchant" if len({x["merchant_id"] for x in chosen_items}) == 1 else "multi_merchant"
        actual = {x["requested_product_id"]: x["quantity"] for x in chosen_items}
        multi_missing = [n["product_id"] for n in needs if n["product_id"] not in actual]
        removed_optional = []
    else:
        chosen_items, removed_optional = _trim_to_budget(db, chosen_items, budget)
    chosen_totals = _totals(db, chosen_items)

    # Compare identical retained products and quantities, not removed items.
    baseline = Decimal("0")
    for item in chosen_items:
        offers = _offers_for_products(db, [item["product_id"]], policy.allowed_categories or [])
        verified_prices = [o["price"] for o in offers if o["merchant_id"] in {m.id for m in verified_merchants}]
        baseline += max([D(item["unit_price"]), *verified_prices]) * int(item["quantity"])
    baseline += chosen_totals["delivery_total"] or Decimal("0")
    baseline = money(baseline)
    savings = money(max(Decimal("0"), baseline - chosen_totals["total"]))

    over_budget = chosen_totals["total"] > budget
    merchants_compared = len(
        {
            o["merchant_id"]
            for need in needs
            for o in _offers_for_products(
                db,
                [c.id for c in _candidate_products(db, need, prefs, policy.allowed_categories or [])],
                policy.allowed_categories or [],
            )
        }
    )

    explanation = _explain(
        intent=intent,
        items=chosen_items,
        totals=chosen_totals,
        budget=budget,
        savings=savings,
        mode=mode,
        merchants_compared=merchants_compared,
        over_budget=over_budget,
        missing=multi_missing,
        removed_optional=removed_optional,
    )

    if partial:
        differences = []
        for n in needs:
            actual_qty = actual.get(n["product_id"], 0)
            if actual_qty < n["quantity"]:
                product = db.get(Product, n["product_id"])
                differences.append(f"{product.name_ka if product else n['product_id']}: {actual_qty}/{n['quantity']} შეფუთვა")
        if differences:
            explanation += " ნაწილობრივი შესრულება: " + "; ".join(differences) + "."
        if intent.get("ai_partial_note"):
            explanation += " AI-ის განმარტება (გადასამოწმებელი): " + intent["ai_partial_note"]
    return {
        "ok": True,
        "mode": mode,
        "items": chosen_items,
        "items_total": chosen_totals["items_total"],
        "delivery_total": chosen_totals["delivery_total"],
        "total": chosen_totals["total"],
        "merchant_ids": chosen_totals["merchant_ids"],
        "deliveries": chosen_totals["deliveries"],
        "baseline_total": baseline,
        "savings": savings,
        "budget": budget,
        "over_budget": bool(over_budget),
        "removed_optional": removed_optional,
        "missing_product_ids": multi_missing,
        "merchants_compared": merchants_compared,
        "options": {
            "single_merchant": [
                {
                    "merchant_id": o["merchant_id"],
                    "merchant_name": o["merchant_name"],
                    "items_total": o["items_total"],
                    "delivery_total": o["delivery_total"],
                    "total": o["total"],
                }
                for o in single_options[:4]
            ],
            "multi_merchant": {
                "items_total": multi_totals["items_total"],
                "delivery_total": multi_totals["delivery_total"],
                "total": multi_totals["total"],
                "merchant_count": len(multi_totals["merchant_ids"]),
            },
        },
        "currency": "GEL",
        "explanation_ka": explanation,
        "estimate_note_ka": "რაოდენობები ისტორიიდან შეფასებულია; შეგიძლიათ შეასწოროთ.",
    }


def _explain(
    *,
    intent: dict[str, Any],
    items: list[dict[str, Any]],
    totals: dict[str, Any],
    budget: Decimal,
    savings: Decimal,
    mode: str,
    merchants_compared: int,
    over_budget: bool,
    missing: list[str],
    removed_optional: list[dict[str, Any]],
) -> str:
    names = ", ".join(i["name_ka"] for i in items[:5])
    if len(items) > 5:
        names += f" და კიდევ {len(items) - 5} პროდუქტი"
    merchant_names = ", ".join(d["merchant_name"] for d in totals["deliveries"])
    parts = [
        f"შევადარე {merchants_compared} ვერიფიცირებული მაღაზია და ავირჩიე "
        f"{'ერთი მაღაზია' if mode == 'single_merchant' else 'მრავალმაღაზიიანი'} კალათა: {merchant_names}.",
        f"კალათაშია {len(items)} პროდუქტი ({names}).",
        f"პროდუქტები: {float(totals['items_total']):.2f} ₾, მიწოდება: {float(totals['delivery_total']):.2f} ₾, "
        f"სულ: {float(totals['total']):.2f} ₾ (ბიუჯეტი {float(budget):.2f} ₾).",
        f"სავარაუდო დაზოგვა ოპტიმიზაციით: {float(savings):.2f} ₾.",
    ]
    if removed_optional:
        parts.append(f"ბიუჯეტის დასაცავად გამოვტოვე {len(removed_optional)} არასავალდებულო პროდუქტი.")
    if missing:
        parts.append(f"{len(missing)} პროდუქტი ვერ მოიძებნა ვერიფიცირებულ მაღაზიებში.")
    if over_budget:
        parts.append("კალათა აჭარბებს მოთხოვნილ ბიუჯეტს — საჭიროა ადამიანის გადაწყვეტილება.")
    parts.append("ფასები დემონსტრაციულია და დადასტურებული არ არის.")
    return " ".join(parts)


def save_basket(db: Session, *, family_id: str, plan: dict[str, Any], run_id: str | None = None, status: str = "proposed") -> Basket:
    basket = Basket(
        family_id=family_id,
        run_id=run_id,
        mode=plan["mode"],
        merchant_ids=plan.get("merchant_ids", []),
        items_total=plan["items_total"],
        delivery_total=plan["delivery_total"],
        total=plan["total"],
        baseline_total=plan.get("baseline_total", plan["total"]),
        savings=plan.get("savings", 0),
        currency=plan.get("currency", "GEL"),
        status=status,
        notes_ka=plan.get("explanation_ka", ""),
    )
    db.add(basket)
    db.flush()
    for item in plan.get("items", []):
        db.add(
            BasketItem(
                basket_id=basket.id,
                product_id=item["product_id"],
                merchant_id=item["merchant_id"],
                name_ka=item["name_ka"],
                category=item["category"],
                quantity=item["quantity"],
                unit_price=item["unit_price"],
                quoted_price=item.get("quoted_price", item["unit_price"]),
                line_total=item["line_total"],
                is_essential=item.get("is_essential", True),
                preferred_brand=item.get("preferred_brand", False),
                reason_ka=item.get("reason_ka", ""),
            )
        )
    db.flush()
    return basket


def basket_payload(db: Session, basket: Basket, include_alternatives: bool = False) -> dict[str, Any]:
    items = list(db.scalars(select(BasketItem).where(BasketItem.basket_id == basket.id).order_by(BasketItem.name_ka)))
    merchant_names = {
        m.id: m.name for m in db.scalars(select(Merchant).where(Merchant.id.in_(basket.merchant_ids or []))).all()
    }
    payload_items = []
    for item in items:
        mp = db.scalar(
            select(MerchantProduct).where(
                MerchantProduct.merchant_id == item.merchant_id, MerchantProduct.product_id == item.product_id
            )
        )
        entry = {
            "id": item.id,
            "product_id": item.product_id,
            "merchant_id": item.merchant_id,
            "merchant_name": merchant_names.get(item.merchant_id, ""),
            "name_ka": item.name_ka,
            "category": item.category,
            "quantity": item.quantity,
            "unit_price": money(item.unit_price),
            "quoted_price": money(item.quoted_price),
            "line_total": money(item.line_total),
            "is_essential": item.is_essential,
            "preferred_brand": item.preferred_brand,
            "reason_ka": item.reason_ka,
            "current_price": money(mp.price) if mp else None,
            "current_stock": mp.stock if mp else None,
        }
        if include_alternatives:
            from ..merchants.catalog import compare_prices

            comparison = compare_prices(db, item.product_id)
            entry["alternatives"] = (comparison or {}).get("offers", [])
        payload_items.append(entry)
    return {
        "id": basket.id,
        "run_id": basket.run_id,
        "mode": basket.mode,
        "merchant_ids": basket.merchant_ids or [],
        "merchant_names": list(merchant_names.values()),
        "items": payload_items,
        "items_total": money(basket.items_total),
        "delivery_total": money(basket.delivery_total),
        "total": money(basket.total),
        "baseline_total": money(basket.baseline_total),
        "savings": money(basket.savings),
        "currency": basket.currency,
        "status": basket.status,
        "notes_ka": basket.notes_ka,
        "created_at": basket.created_at.isoformat() + "Z",
    }
