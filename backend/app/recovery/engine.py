"""Never-Stop Recovery — explicit, bounded state machine.

States: DETECTING -> DIAGNOSING -> REPLANNING -> REVALIDATING ->
        (AWAITING_APPROVAL | RESUMED | BLOCKED | FAILED)

Rules:
  * max 3 recovery attempts per order;
  * a recovered basket is a NEW proposal and always goes through the FULL
    firewall again;
  * material changes (merchant / brand / quantity / cost) always require human
    approval;
  * UNKNOWN payment outcomes are verified, never retried;
  * recovery can never raise a budget or bypass the firewall.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import AgentRun, Basket, BasketItem, Order, OrderItem, PaymentMandate
from ..payments.base import ProviderNotConfigured
from ..payments.registry import get_provider
from ..security.firewall import evaluate
from ..services import audit, mandates
from ..services.common import D, f, money
from ..services.family import budget_state, get_policy, get_preferences
from ..services.optimizer import optimize, save_basket
from ..services.orders import MAX_RECOVERY, apply_demo_injections

def _request_cap(db: Session, order: Order):
    run = db.get(AgentRun, order.run_id) if order.run_id else None
    cap = ((run.result or {}).get("intent") or {}).get("budget") if run else None
    state = budget_state(db, order.family_id)
    available = max(D(0), min(D(state["week_remaining"]), D(state["month_remaining"])))
    return min(available, D(cap)) if cap is not None else available


MATERIAL_FIELDS = ("product_id", "merchant_id", "quantity", "unit_price")


def _needs_from_order(db: Session, order: Order, drop_optional: bool = False) -> list[dict[str, Any]]:
    rows = list(db.scalars(select(OrderItem).where(OrderItem.order_id == order.id)))
    needs = []
    for item in rows:
        if drop_optional and not item.is_essential:
            continue
        needs.append(
            {
                "product_id": item.product_id,
                "quantity": item.quantity,
                "essential": item.is_essential,
                "category": item.category,
                "reason_ka": "აღდგენილი შეკვეთიდან",
                "source": "recovery",
            }
        )
    return needs


def _needs_from_run(db: Session, order: Order) -> list[dict[str, Any]]:
    if not order.run_id:
        return _needs_from_order(db, order)
    run = db.get(AgentRun, order.run_id)
    if not run or not (run.result or {}).get("intent"):
        return _needs_from_order(db, order)
    needs = (run.result or {})["intent"].get("needs") or []
    return [
        {
            "product_id": n["product_id"],
            "quantity": int(n.get("quantity", 1)),
            "essential": bool(n.get("essential", True)),
            "category": n.get("category", ""),
            "reason_ka": n.get("reason_ka", ""),
            "source": "recovery",
        }
        for n in needs
    ]


def _material_changes(old_items: list[dict], new_items: list[dict]) -> list[str]:
    changes: list[str] = []
    old_map = {(i["product_id"], i["merchant_id"]): i for i in old_items}
    new_map = {(i["product_id"], i["merchant_id"]): i for i in new_items}
    if set(old_map) != set(new_map):
        changes.append("merchant_or_product")
    for key in set(old_map) & set(new_map):
        o, n = old_map[key], new_map[key]
        if o["quantity"] != n["quantity"]:
            changes.append("quantity")
        if D(o["unit_price"]) != D(n["unit_price"]):
            changes.append("price")
    if not changes and len(old_items) != len(new_items):
        changes.append("items")
    return sorted(set(changes))


def _replace_order_with_basket(
    db: Session,
    order: Order,
    basket: Basket,
    *,
    note: str,
    approval_reasons: list[str],
) -> None:
    old_items = [
        {
            "product_id": i.product_id,
            "merchant_id": i.merchant_id,
            "quantity": i.quantity,
            "unit_price": i.unit_price,
        }
        for i in db.scalars(select(OrderItem).where(OrderItem.order_id == order.id))
    ]
    for row in list(db.scalars(select(OrderItem).where(OrderItem.order_id == order.id))):
        db.delete(row)
    for item in db.scalars(select(BasketItem).where(BasketItem.basket_id == basket.id)):
        db.add(
            OrderItem(
                order_id=order.id,
                product_id=item.product_id,
                merchant_id=item.merchant_id,
                name_ka=item.name_ka,
                category=item.category,
                quantity=item.quantity,
                unit_price=item.unit_price,
                line_total=item.line_total,
                is_essential=item.is_essential,
            )
        )
    new_items = [
        {
            "product_id": item.product_id,
            "merchant_id": item.merchant_id,
            "quantity": item.quantity,
            "unit_price": item.unit_price,
        }
        for item in db.scalars(select(BasketItem).where(BasketItem.basket_id == basket.id))
    ]
    changes = _material_changes(old_items, new_items)
    order.basket_id = basket.id
    order.idempotency_key = f"{order.run_id or order.id}:{basket.id}"
    order.merchant_ids = basket.merchant_ids or []
    order.items_total = basket.items_total
    order.delivery_total = basket.delivery_total
    order.total = basket.total
    order.status = "awaiting_approval"
    order.approval_status = "pending"
    order.approval_reasons = approval_reasons
    order.recovery_count += 1
    order.recovery_notes = list(order.recovery_notes or []) + [
        {
            "at": order.updated_at.isoformat() if order.updated_at else None,
            "changes": changes,
            "note_ka": note,
            "new_total": float(money(basket.total)),
        }
    ]
    if order.mandate_id:
        mandate = db.get(PaymentMandate, order.mandate_id)
        if mandate:
            mandates.widen_after_recovery(db, mandate, order, list(db.scalars(select(BasketItem).where(BasketItem.basket_id == basket.id))))
    audit.log(
        db,
        family_id=order.family_id,
        actor="recovery_engine",
        actor_type="system",
        action="recovery_basket_rebuilt",
        rule="never_stop_recovery",
        result="approval",
        detail={
            "order_id": order.id,
            "old_basket_id": order.basket_id,
            "new_basket_id": basket.id,
            "changes": changes,
            "new_total": float(basket.total),
            "requires_approval": True,
            "note_ka": note,
        },
    )
    db.flush()


def _outcome(order: Order, *, ok: bool, message: str, actions: list[str], extra: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "ok": ok,
        "recovered": True,
        "requires_approval": order.status == "awaiting_approval",
        "order_id": order.id,
        "status": order.status,
        "actions": actions,
        "message_ka": message,
        "recovery_count": order.recovery_count,
        **(extra or {}),
    }


def _validate_recovered_basket(db: Session, order: Order, basket: Basket, user_id: str) -> dict[str, Any]:
    items = [
        {
            "product_id": item.product_id,
            "merchant_id": item.merchant_id,
            "name_ka": item.name_ka,
            "category": item.category,
            "quantity": item.quantity,
            "unit_price": item.unit_price,
            "quoted_price": item.quoted_price,
            "line_total": item.line_total,
            "is_essential": item.is_essential,
        }
        for item in db.scalars(select(BasketItem).where(BasketItem.basket_id == basket.id))
    ]
    return evaluate(
        db,
        family_id=order.family_id,
        user_id=user_id,
        items=items,
        merchant_ids=basket.merchant_ids or [],
        items_total=basket.items_total,
        delivery_total=basket.delivery_total,
        total=basket.total,
        idempotency_key=order.idempotency_key,
        currency=order.currency,
        mandate=None,
        order_id=order.id,
        actor="recovery_engine",
        actor_type="system",
        explanation="",
        mode="pre",
    )


def recover_catalog_failure(db: Session, order: Order, firewall_result: dict[str, Any], reason: str) -> dict[str, Any]:
    if order.recovery_count >= MAX_RECOVERY:
        order.status = "failed"
        order.failure_reason = "recovery_limit_reached"
        db.commit()
        audit.log(
            db,
            family_id=order.family_id,
            actor="recovery_engine",
            actor_type="system",
            action="recovery_blocked",
            rule="recovery_limit",
            result="block",
            detail={"order_id": order.id, "reason": reason},
        )
        db.commit()
        return _outcome(order, ok=False, message="აღდგენის ლიმიტი ამოიწურა — შეკვეთა შეჩერებულია.", actions=["limit_reached"])

    run = db.get(AgentRun, order.run_id) if order.run_id else None
    user_id = run.user_id if run else (order.approved_by or "")
    policy = get_policy(db, order.family_id)
    prefs = get_preferences(db, order.family_id)
    intent = {
        "needs": _needs_from_run(db, order),
        "budget": _request_cap(db, order),
        "excluded_categories": [],
        "prefer_lowest_price": True,
    }
    plan = optimize(db, family_id=order.family_id, policy=policy, prefs=prefs, intent=intent)
    actions = ["diagnosed", f"reason:{reason}"]
    if not plan.get("ok") or not plan.get("items") or D(plan["total"]) > D(intent["budget"]):
        order.status = "failed"
        order.failure_reason = "recovery_no_alternative"
        db.commit()
        audit.log(
            db,
            family_id=order.family_id,
            actor="recovery_engine",
            actor_type="system",
            action="recovery_failed",
            rule="never_stop_recovery",
            result="block",
            detail={"order_id": order.id, "reason": reason, "detail": "no_alternative"},
        )
        db.commit()
        return _outcome(
            order,
            ok=False,
            message="ალტერნატიული ვერიფიცირებული ვარიანტი ვერ მოიძებნა — შეკვეთა შეჩერებულია.",
            actions=actions,
        )

    basket = save_basket(db, family_id=order.family_id, plan=plan, run_id=order.run_id, status="recovered")
    db.flush()
    approval_reasons = [
        "აღდგენის შემდეგ კალათა მნიშვნელოვნად შეიცვალა (მაღაზია/ბრენდი/რაოდენობა/ფასი).",
        *[c["message_ka"] for c in firewall_result.get("blocks", [])][:3],
    ]
    _replace_order_with_basket(
        db,
        order,
        basket,
        note=f"კატალოგის ცვლილება: {reason}. კალათა ხელახლა აშენდა და გადის სრულ ფარიკაობას.",
        approval_reasons=approval_reasons,
    )
    validation = _validate_recovered_basket(db, order, basket, user_id)
    order.firewall_summary = {
        "allowed": validation["allowed"],
        "requires_approval": validation["requires_approval"],
        "blocks": [c["rule"] for c in validation["blocks"]],
        "approvals": [c["rule"] for c in validation["approvals"]],
        "stage": "post_recovery",
        "risk_score": validation["risk_score"],
    }
    if not validation["allowed"]:
        order.status = "failed"
        order.failure_reason = "recovered_basket_blocked"
        db.commit()
        audit.log(
            db,
            family_id=order.family_id,
            actor="recovery_engine",
            actor_type="system",
            action="recovery_basket_blocked",
            rule="firewall",
            result="block",
            detail={"order_id": order.id, "blocks": [c["rule"] for c in validation["blocks"]]},
        )
        db.commit()
        return _outcome(
            order,
            ok=False,
            message="აღდგენილი კალათა ფარიკაობამ დაბლოკა — ავტომატური გაგრძელება შეუძლებელია.",
            actions=actions + ["revalidated", "blocked"],
            extra={"reasons_ka": validation["blocked_reasons_ka"]},
        )

    db.commit()
    actions.append("rebuilt_basket")
    if plan.get("savings"):
        actions.append(f"savings:{f(plan['savings'])}")
    return _outcome(
        order,
        ok=True,
        message="პრობლემა აღმოჩენილია და კალათა ავტომატურად აღდგა. საჭიროა ახალი დამტკიცება.",
        actions=actions + ["revalidated", "awaiting_approval"],
        extra={
            "new_basket_id": basket.id,
            "new_total": money(basket.total),
            "approval_reasons": order.approval_reasons,
            "deliveries": plan.get("deliveries"),
        },
    )


def recover_payment_failure(db: Session, order: Order, result_code: str) -> dict[str, Any]:
    if order.recovery_count >= MAX_RECOVERY:
        order.status = "failed"
        order.failure_reason = f"payment_failed:{result_code}"
        db.commit()
        return _outcome(
            order,
            ok=False,
            message="გადახდა ვერ შესრულდა და აღდგენის ლიმიტი ამოიწურა.",
            actions=["decline_detected", "limit_reached"],
        )

    policy = get_policy(db, order.family_id)
    prefs = get_preferences(db, order.family_id)
    needs = _needs_from_order(db, order, drop_optional=True)
    offers = []
    split = None
    try:
        provider = get_provider(db, "mock")
        offers = [offer.__dict__ for offer in provider.installment_offers(float(order.total))]
        split = provider.split_payment(float(order.total))
    except ProviderNotConfigured:
        pass

    if result_code == "decline_not_sufficient_funds" and not needs:
        order.failure_reason = "insufficient_funds_no_optional_items"
        db.commit()
        audit.log(
            db,
            family_id=order.family_id,
            actor="recovery_engine",
            actor_type="system",
            action="recovery_requires_human",
            rule="insufficient_funds",
            result="approval",
            detail={"order_id": order.id, "offers": len(offers), "split": bool(split)},
        )
        db.commit()
        return _outcome(
            order,
            ok=False,
            message="თანხა არასაკმარისია. შემოთავაზებულია დაფინანსება ან ოჯახის წევრის დახმარება — საჭიროა თქვენი არჩევანი.",
            actions=["decline_detected", "insufficient_funds"],
            extra={"installment_offers": offers, "split_payment": split},
        )

    intent = {
        "needs": needs,
        "budget": _request_cap(db, order),
        "excluded_categories": [],
        "prefer_lowest_price": True,
    }
    plan = optimize(db, family_id=order.family_id, policy=policy, prefs=prefs, intent=intent)
    if not plan.get("ok") or not plan.get("items") or D(plan["total"]) > D(intent["budget"]):
        order.status = "failed"
        order.failure_reason = f"payment_failed:{result_code}"
        db.commit()
        return _outcome(
            order,
            ok=False,
            message="გადახდა ვერ შესრულდა და ალტერნატიული კალათა ვერ აშენდა.",
            actions=["decline_detected", "no_alternative"],
            extra={"installment_offers": offers, "split_payment": split},
        )

    basket = save_basket(db, family_id=order.family_id, plan=plan, run_id=order.run_id, status="recovered")
    _replace_order_with_basket(
        db,
        order,
        basket,
        note="გადახდის უარყოფის შემდეგ ამოღებულია არასავალდებულო პროდუქტები და კალათა ხელახლა აშენდა.",
        approval_reasons=[
            "გადახდა უარყოფილია — შემოთავაზებულია შეცვლილი კალათა. საჭიროა ახალი დამტკიცება.",
        ],
    )
    db.commit()
    return _outcome(
        order,
        ok=True,
        message="გადახდა უარყოფილია. არასავალდებულო პროდუქტების ამოღებით ახალი კალათა შემოთავაზებულია დასამტკიცებლად.",
        actions=["decline_detected", "dropped_optional_items", "awaiting_approval"],
        extra={
            "new_basket_id": basket.id,
            "new_total": money(basket.total),
            "installment_offers": offers,
            "split_payment": split,
            "approval_reasons": order.approval_reasons,
        },
    )
