"""Commerce Executor: turns an approved basket into an order, runs the firewall
again at payment time, pays through the provider adapter and verifies the result.

Security invariants:
  * The planner never calls this module directly; only backend routes/executor.
  * No payment without an approved mandate and a clean firewall result.
  * Unknown payment status is never retried; it is verified first.
"""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    Basket,
    BasketItem,
    DemoFlag,
    Merchant,
    MerchantProduct,
    Notification,
    Order,
    OrderItem,
    PaymentMandate,
    Product,
    RecurringPurchase,
    ShoppingHistory,
    TrackingEvent,
    Transaction,
    utcnow,
)
from ..payments.base import PaymentError, ProviderNotConfigured
from ..payments.registry import get_provider
from ..security.firewall import evaluate
from . import audit, demo, mandates
from .common import D, f, iso, money

MAX_RECOVERY = 3
PAYABLE_STATUSES = {"draft", "approved", "awaiting_approval", "failed"}


def _basket_items(db: Session, basket_id: str) -> list[BasketItem]:
    return list(
        db.scalars(select(BasketItem).where(BasketItem.basket_id == basket_id).order_by(BasketItem.name_ka))
    )


def _order_items_payload(db: Session, order: Order) -> list[dict[str, Any]]:
    rows = list(db.scalars(select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.name_ka)))
    merchant_names = {
        m.id: m.name for m in db.scalars(select(Merchant).where(Merchant.id.in_(order.merchant_ids or [])))
    }
    return [
        {
            "product_id": row.product_id,
            "merchant_id": row.merchant_id,
            "merchant_name": merchant_names.get(row.merchant_id, ""),
            "name_ka": row.name_ka,
            "category": row.category,
            "quantity": row.quantity,
            "unit_price": money(row.unit_price),
            "line_total": money(row.line_total),
            "is_essential": row.is_essential,
        }
        for row in rows
    ]


def build_order(
    db: Session,
    *,
    family_id: str,
    user_id: str,
    basket: Basket,
    run_id: str | None,
    explanation: str,
    requires_approval: bool,
    approval_reasons: list[str],
    firewall_summary: dict[str, Any],
) -> Order:
    items = _basket_items(db, basket.id)
    idempotency_key = f"{run_id or 'manual'}:{basket.id}"
    order = Order(
        family_id=family_id,
        run_id=run_id,
        basket_id=basket.id,
        merchant_ids=basket.merchant_ids or [],
        status="awaiting_approval" if requires_approval else "draft",
        approval_status="pending" if requires_approval else "not_required",
        items_total=basket.items_total,
        delivery_total=basket.delivery_total,
        total=basket.total,
        currency=basket.currency,
        idempotency_key=idempotency_key,
        explanation_ka=explanation,
        approval_reasons=approval_reasons,
        firewall_summary=firewall_summary,
    )
    db.add(order)
    db.flush()
    for item in items:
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
    from .family import get_policy

    policy = get_policy(db, family_id)
    mandate = mandates.create_mandate(
        db,
        user_id=user_id,
        family_id=family_id,
        order_id=order.id,
        total=basket.total,
        merchant_ids=basket.merchant_ids or [],
        categories=sorted({item.category for item in items}),
        expires_days=policy.mandate_expiry_days,
        requires_approval=requires_approval,
        idempotency_key=f"{idempotency_key}:mandate",
    )
    order.mandate_id = mandate.id
    audit.log(
        db,
        family_id=family_id,
        actor="commerce_executor",
        actor_type="system",
        action="order_proposed",
        rule="order_lifecycle",
        result="info",
        detail={
            "order_id": order.id,
            "basket_id": basket.id,
            "total": float(basket.total),
            "requires_approval": requires_approval,
            "approval_reasons": approval_reasons,
            "idempotency_key": idempotency_key,
        },
    )
    db.commit()
    return order


def apply_demo_injections(db: Session, order: Order) -> list[dict[str, Any]]:
    """Simulate a change between proposal and payment (one-shot per order).

    This mutates the demo catalog exactly once (recovery_count == 0), so the
    recovery path can be demonstrated end-to-end without pretending the change
    happened earlier. Every injection is audited.
    """
    applied: list[dict[str, Any]] = []
    if order.recovery_count > 0:
        return applied
    flags = demo.all_flags(db)
    items = list(db.scalars(select(OrderItem).where(OrderItem.order_id == order.id)))

    if flags.get("out_of_stock"):
        target = demo.FLAG_TARGETS["out_of_stock"]
        touched = 0
        for item in items:
            if item.product_id == target:
                mp = db.scalar(
                    select(MerchantProduct).where(
                        MerchantProduct.merchant_id == item.merchant_id,
                        MerchantProduct.product_id == item.product_id,
                    )
                )
                if mp and mp.stock > 0:
                    mp.stock = 0
                    touched += 1
        if touched:
            applied.append(
                {
                    "type": "out_of_stock",
                    "product_id": target,
                    "note_ka": "დემო ინექცია: მარაგი ამოიწურა გადახდამდე.",
                }
            )

    if flags.get("price_changed"):
        target = demo.FLAG_TARGETS["price_changed"]
        items = list(db.scalars(select(OrderItem).where(OrderItem.order_id == order.id)))
        for item in items:
            if item.product_id == target:
                mp = db.scalar(
                    select(MerchantProduct).where(
                        MerchantProduct.merchant_id == item.merchant_id,
                        MerchantProduct.product_id == item.product_id,
                    )
                )
                if mp:
                    old_price = money(mp.price)
                    new_price = money(old_price * Decimal("1.10"))
                    mp.price = new_price
                    applied.append(
                        {
                            "type": "price_change",
                            "product_id": target,
                            "old_price": f(old_price),
                            "new_price": f(new_price),
                            "note_ka": "დემო ინექცია: ფასი გაიზარდა 10%-ით გადახდამდე.",
                        }
                    )
                    break

    if flags.get("merchant_unavailable"):
        for mid in order.merchant_ids or []:
            merchant = db.get(Merchant, mid)
            if merchant and merchant.available:
                merchant.available = False
                applied.append(
                    {
                        "type": "merchant_unavailable",
                        "merchant_id": mid,
                        "note_ka": f"დემო ინფექცია: მაღაზია „{merchant.name}“ გახდა მიუწვდომელი.",
                    }
                )

    if applied:
        db.flush()
        audit.log(
            db,
            family_id=order.family_id,
            actor="demo_harness",
            actor_type="system",
            action="demo_failure_injected",
            rule="demo_scenario",
            result="info",
            detail={"order_id": order.id, "injections": applied},
        )
        db.commit()
    return applied


def _load_items_for_firewall(db: Session, order: Order, basket: Basket) -> list[dict[str, Any]]:
    items = _basket_items(db, basket.id)
    return [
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
        for item in items
    ]


def execute_order(
    db: Session,
    order: Order,
    *,
    actor: str = "commerce_executor",
    actor_type: str = "commerce_executor",
    user_id: str | None = None,
) -> dict[str, Any]:
    order = db.get(Order, order.id)
    if not order:
        return {"ok": False, "error": "order_not_found"}

    # Idempotent short-circuits.
    if order.status == "completed":
        tx = db.scalar(
            select(Transaction).where(Transaction.order_id == order.id, Transaction.status == "succeeded")
        )
        return {
            "ok": True,
            "duplicate": True,
            "order_id": order.id,
            "status": order.status,
            "message_ka": "შეკვეთა უკვე გადახდილია — განმეორებითი გადახდა დაბლოკილია.",
            "transaction_id": tx.id if tx else None,
        }
    if order.status in ("rejected", "cancelled") or order.approval_status == "rejected":
        return {"ok": False, "error": "order_not_payable"}
    if order.status in ("unknown", "processing"):
        return {
            "ok": False,
            "requires_verification": True,
            "order_id": order.id,
            "status": order.status,
            "message_ka": "გადახდის სტატუსი უცნობია. საჭიროა სტატუსის გადამოწმება — ხელახალი გადახდა დაუშვებელია.",
        }
    if order.status == "awaiting_approval" and order.approval_status != "approved":
        return {
            "ok": False,
            "requires_approval": True,
            "order_id": order.id,
            "status": order.status,
            "approval_reasons": order.approval_reasons or [],
            "message_ka": "შეკვეთა ელოდება ადამიანის დამტკიცებას.",
        }

    basket = db.get(Basket, order.basket_id) if order.basket_id else None
    if not basket:
        order.status = "failed"
        order.failure_reason = "basket_missing"
        db.commit()
        return {"ok": False, "error": "basket_missing", "message_ka": "კალათა ვერ მოიძებნა."}

    user_id = user_id or order.approved_by
    if not user_id:
        from ..models import AgentRun

        run = db.get(AgentRun, order.run_id) if order.run_id else None
        user_id = run.user_id if run else ""
    if not user_id:
        order.status = "failed"
        order.failure_reason = "missing_actor"
        db.commit()
        return {"ok": False, "error": "missing_actor", "message_ka": "მომხმარებელი ვერ დადგინდა."}

    from ..models import AgentRun
    from ..security.injection import scan_text
    origin_run = db.get(AgentRun, order.run_id) if order.run_id else None
    original_budget = ((origin_run.result or {}).get("intent") or {}).get("budget") if origin_run else None
    unsafe_request = bool(origin_run and scan_text(origin_run.request_text)["detected"])
    over_cap = original_budget is not None and max(D(order.total), D(basket.total)) > D(original_budget)
    if unsafe_request or over_cap:
        rule = "prompt_injection_user_request" if unsafe_request else "request_budget"
        order.status = "failed"
        order.failure_reason = rule
        audit.log(db, family_id=order.family_id, actor=actor, actor_type=actor_type,
                  action="payment_blocked_by_request_guard", rule=rule, result="block",
                  detail={"order_id": order.id})
        db.commit()
        return {"ok": False, "blocked_by_firewall": True, "status": "failed",
                "order_id": order.id, "message_ka": "გადახდა დაბლოკილია: მოთხოვნის უსაფრთხოების ან ბიუჯეტის შეზღუდვა."}

    mandate = db.get(PaymentMandate, order.mandate_id) if order.mandate_id else None

    # Simulate catalog changes between proposal and payment (demo only).
    injections = apply_demo_injections(db, order)

    if order.status == "failed":
        # A failed order can only be retried by explicit human approval of an alternative.
        if order.approval_status != "approved":
            return {
                "ok": False,
                "requires_approval": True,
                "order_id": order.id,
                "status": order.status,
                "message_ka": "წარუმატებელი შეკვეთა საჭიროებს ახალ დამტკიცებას.",
            }
        order.status = "approved"

    items = _load_items_for_firewall(db, order, basket)
    result = evaluate(
        db,
        family_id=order.family_id,
        user_id=user_id,
        items=items,
        merchant_ids=order.merchant_ids or [],
        items_total=basket.items_total,
        delivery_total=basket.delivery_total,
        total=basket.total,
        idempotency_key=order.idempotency_key,
        currency=order.currency,
        mandate=mandate,
        order_id=order.id,
        actor=actor,
        actor_type=actor_type,
        explanation=order.explanation_ka,
        mode="payment",
    )
    order.firewall_summary = {
        "allowed": result["allowed"],
        "requires_approval": result["requires_approval"],
        "blocks": [c["rule"] for c in result["blocks"]],
        "approvals": [c["rule"] for c in result["approvals"]],
        "flags": [c["rule"] for c in result["flags"]],
        "risk_score": result["risk_score"],
    }

    if not result["allowed"]:
        rules = {c["rule"] for c in result["blocks"]}
        recoverable = rules.intersection({"stock_available", "price_change", "merchant_available"})
        if recoverable and order.recovery_count < MAX_RECOVERY:
            from ..recovery.engine import recover_catalog_failure

            outcome = recover_catalog_failure(db, order, result, reason=";".join(sorted(recoverable)))
            return outcome
        order.status = "failed"
        order.failure_reason = "; ".join(sorted(rules))
        order.approval_reasons = result["blocked_reasons_ka"]
        db.commit()
        audit.log(
            db,
            family_id=order.family_id,
            actor="commerce_executor",
            actor_type="system",
            action="payment_blocked_by_firewall",
            rule="firewall",
            result="block",
            detail={"order_id": order.id, "blocks": sorted(rules), "reasons": result["blocked_reasons_ka"]},
        )
        db.commit()
        return {
            "ok": False,
            "blocked_by_firewall": True,
            "order_id": order.id,
            "status": order.status,
            "blocks": sorted(rules),
            "message_ka": "უსაფრთხოების ფარიკაობამ დაბლოკა გადახდა.",
            "reasons_ka": result["blocked_reasons_ka"],
        }

    if result["requires_approval"] and order.approval_status != "approved":
        order.status = "awaiting_approval"
        order.approval_status = "pending"
        order.approval_reasons = result["approval_reasons_ka"]
        if mandate:
            mandate.approval_status = "pending"
        db.commit()
        return {
            "ok": False,
            "requires_approval": True,
            "order_id": order.id,
            "status": order.status,
            "approval_reasons": result["approval_reasons_ka"],
            "message_ka": "საჭიროა ადამიანის დამტკიცება.",
        }

    from ..config import settings
    if settings.flitt_enabled:
        from ..payments.flitt import card_ready
        if not card_ready(order.family_id):
            return {"ok": False, "error": "card_not_connected", "order_id": order.id,
                    "message_ka": "ოჯახის გვერდზე დააკავშირეთ Flitt სატესტო ბარათი და შემდეგ განაგრძეთ."}
    # Prevent double-charging if a successful/processing txn already exists.
    existing = list(db.scalars(select(Transaction).where(Transaction.order_id == order.id)))
    if any(tx.status == "succeeded" for tx in existing):
        order.status = "completed"
        db.commit()
        return {"ok": True, "duplicate": True, "order_id": order.id, "status": order.status}
    if any(tx.status in ("processing", "unknown", "created") for tx in existing):
        order.status = "unknown"
        db.commit()
        return {
            "ok": False,
            "requires_verification": True,
            "order_id": order.id,
            "message_ka": "მიმდინარე გადახდა არსებობს — ჯერ შეამოწმეთ სტატუსი.",
        }

    order.status = "processing"
    db.flush()
    provider_ref = f"mock_{order.id}_{utcnow().strftime('%H%M%S%f')}"
    from ..config import settings
    provider_name = "flitt" if settings.flitt_enabled else "mock"
    if provider_name == "flitt":
        import uuid
        provider_ref = "gfm_" + uuid.uuid4().hex
    tx = Transaction(
        order_id=order.id,
        mandate_id=mandate.id if mandate else None,
        provider=provider_name,
        provider_ref=provider_ref,
        status="created",
        amount=basket.total,
        currency=order.currency,
        idempotency_key=f"{order.idempotency_key}:payment:{len(existing) + 1}",
        raw={"sandbox": True},
    )
    db.add(tx)
    db.commit()

    try:
        provider = get_provider(db, provider_name)
        pay_result = provider.pay(order, mandate, provider_ref)
    except ProviderNotConfigured as exc:
        order.status = "failed"
        order.failure_reason = "provider_not_configured"
        tx.status = "failed"
        tx.result_code = "provider_not_configured"
        tx.provider_status = str(exc)
        db.commit()
        audit.log(
            db,
            family_id=order.family_id,
            actor="commerce_executor",
            actor_type="system",
            action="payment_error",
            rule="provider",
            result="error",
            detail={"order_id": order.id, "error": str(exc)},
        )
        db.commit()
        return {"ok": False, "error": "provider_not_configured", "message_ka": str(exc), "order_id": order.id}
    except Exception as exc:  # unknown outcome: never retry blindly
        order.status = "unknown"
        order.failure_reason = "provider_exception"
        tx.status = "unknown"
        tx.provider_status = "exception"
        tx.result_code = "provider_exception"
        tx.raw = {"error": str(exc), "sandbox": True}
        db.commit()
        audit.log(
            db,
            family_id=order.family_id,
            actor="commerce_executor",
            actor_type="system",
            action="payment_unknown",
            rule="no_blind_retry",
            result="block",
            detail={"order_id": order.id, "error": str(exc)},
        )
        db.commit()
        return {
            "ok": False,
            "requires_verification": True,
            "order_id": order.id,
            "status": "unknown",
            "message_ka": "გადახდის შედეგი უცნობია — საჭიროა სტატუსის გადამოწმება.",
        }

    tx.status = pay_result.status
    tx.provider_status = pay_result.provider_status
    tx.result_code = pay_result.result_code
    tx.raw = pay_result.raw or {}
    tx.is_sandbox = pay_result.is_sandbox
    if pay_result.redirect_url:
        tx.raw = {**tx.raw, "redirect_url": pay_result.redirect_url}

    if pay_result.status == "succeeded":
        complete_order(db, order, tx)
        return {
            "ok": True,
            "order_id": order.id,
            "status": order.status,
            "transaction": transaction_payload(tx),
            "message_ka": "გადახდა დადასტურდა სანდბოქსის პროვაიდერის მიერ.",
            "sandbox": True,
        }
    if pay_result.status in ("failed",):
        order.status = "failed"
        order.failure_reason = pay_result.result_code or "payment_failed"
        db.commit()
        audit.log(
            db,
            family_id=order.family_id,
            actor="payment_provider",
            actor_type="provider",
            action="payment_failed",
            rule="payment_status",
            result="block",
            detail={"order_id": order.id, "result_code": pay_result.result_code, "provider_status": pay_result.provider_status},
        )
        db.commit()
        if provider_name == "flitt":
            return {"ok": False, "status": "failed", "order_id": order.id, "message_ka": "Flitt გადახდა უარყოფილია."}
        from ..recovery.engine import recover_payment_failure

        outcome = recover_payment_failure(db, order, pay_result.result_code or "decline_general")
        return outcome
    if pay_result.status == "unknown":
        order.status = "unknown"
        order.failure_reason = pay_result.result_code or "unknown_status"
        db.commit()
        audit.log(
            db,
            family_id=order.family_id,
            actor="payment_provider",
            actor_type="provider",
            action="payment_unknown",
            rule="no_blind_retry",
            result="block",
            detail={"order_id": order.id, "result_code": pay_result.result_code},
        )
        db.commit()
        return {
            "ok": False,
            "requires_verification": True,
            "order_id": order.id,
            "status": "unknown",
            "message_ka": "გადახდის სტატუსი უცნობია. განმეორებითი გადახდა აკრძალულია — საჭიროა სტატუსის გადამოწმება.",
            "transaction": transaction_payload(tx),
        }

    # processing / authorized (e.g. redirect checkout)
    order.status = "processing"
    db.commit()
    return {
        "ok": False,
        "processing": True,
        "order_id": order.id,
        "status": order.status,
        "redirect_url": pay_result.redirect_url,
        "transaction": transaction_payload(tx),
        "message_ka": "გადახდა დამუშავების პროცესშია — დასრულება დადასტურდება callback-ით ან სტატუსის გადამოწმებით.",
    }


def complete_order(db: Session, order: Order, tx: Transaction) -> None:
    if order.status == "completed" and order.completed_at is not None:
        return
    order.status = "completed"
    order.completed_at = utcnow()
    tx.status = "succeeded"
    tx.provider_status = tx.provider_status or "Succeeded"
    db.flush()
    audit.log(
        db,
        family_id=order.family_id,
        actor="payment_provider",
        actor_type="provider",
        action="payment_verified",
        rule="payment_status",
        result="allow",
        detail={
            "order_id": order.id,
            "transaction_id": tx.id,
            "amount": float(tx.amount),
            "provider": tx.provider,
            "sandbox": tx.is_sandbox,
        },
    )
    update_memory_after_order(db, order)
    db.add(
        Notification(
            family_id=order.family_id,
            kind="order_completed",
            title="შეკვეთა დასრულდა",
            body=f"შეკვეთა {order.id} გადახდილია სანდბოქსში ({float(order.total):.2f} ₾).",
        )
    )
    seed_tracking_events(db, order)
    db.commit()


def seed_tracking_events(db: Session, order: Order) -> None:
    existing = db.scalar(select(TrackingEvent).where(TrackingEvent.order_id == order.id))
    if existing:
        return
    db.add_all(
        [
            TrackingEvent(
                order_id=order.id,
                code="order_confirmed",
                description_ka="შეკვეთა დადასტურებულია მაღაზიაში.",
                verified=True,
                occurred_at=order.completed_at or utcnow(),
            ),
            TrackingEvent(
                order_id=order.id,
                code="payment_verified",
                description_ka="გადახდა დადასტურებულია პროვაიდერის მიერ (სანდბოქსი).",
                verified=True,
                occurred_at=order.completed_at or utcnow(),
            ),
        ]
    )


def update_memory_after_order(db: Session, order: Order) -> None:
    from statistics import median

    items = list(db.scalars(select(OrderItem).where(OrderItem.order_id == order.id)))
    now = utcnow()
    for item in items:
        db.add(
            ShoppingHistory(
                family_id=order.family_id,
                merchant_id=item.merchant_id,
                product_id=item.product_id,
                quantity=item.quantity,
                unit_price=item.unit_price,
                purchased_at=now,
                source="app",
                is_demo=True,
            )
        )
        rec = db.scalar(
            select(RecurringPurchase).where(
                RecurringPurchase.family_id == order.family_id, RecurringPurchase.product_id == item.product_id
            )
        )
        history = list(
            db.scalars(
                select(ShoppingHistory)
                .where(
                    ShoppingHistory.family_id == order.family_id,
                    ShoppingHistory.product_id == item.product_id,
                )
                .order_by(ShoppingHistory.purchased_at.desc())
                .limit(8)
            )
        )
        dates = sorted({row.purchased_at for row in history})
        intervals = [
            (dates[i + 1] - dates[i]).total_seconds() / 86400 for i in range(len(dates) - 1) if dates[i + 1] > dates[i]
        ]
        interval = float(median(intervals)) if intervals else (rec.avg_interval_days if rec else 7.0)
        interval = max(0.5, min(interval, 120))
        if rec:
            rec.avg_quantity = round(float(median([row.quantity for row in history])), 2) if history else float(item.quantity)
            rec.avg_interval_days = round(interval, 2)
            rec.last_purchased_at = now
            rec.next_expected_at = now + timedelta(days=interval)
            rec.confidence = min(0.95, 0.5 + 0.05 * len(dates))
        else:
            db.add(
                RecurringPurchase(
                    family_id=order.family_id,
                    product_id=item.product_id,
                    avg_interval_days=round(interval, 2),
                    avg_quantity=float(item.quantity),
                    last_purchased_at=now,
                    next_expected_at=now + timedelta(days=interval),
                    confidence=0.5,
                    is_estimate=True,
                )
            )


def verify_order_status(db: Session, order: Order) -> dict[str, Any]:
    txs = list(
        db.scalars(
            select(Transaction)
            .where(Transaction.order_id == order.id)
            .order_by(Transaction.created_at.desc())
        )
    )
    if not txs:
        return {"ok": False, "error": "no_transaction", "message_ka": "გადახდის ტრანზაქცია არ არსებობს."}
    tx = txs[0]
    if tx.status in ("succeeded", "refunded"):
        return {"ok": True, "status": order.status, "transaction_status": tx.status, "already_final": True}

    try:
        provider = get_provider(db, tx.provider)
        result = provider.get_status(tx.provider_ref)
    except ProviderNotConfigured as exc:
        return {"ok": False, "error": "provider_not_configured", "message_ka": str(exc)}

    audit.log(
        db,
        family_id=order.family_id,
        actor="commerce_executor",
        actor_type="system",
        action="payment_status_verified",
        rule="status_verification",
        result="info",
        detail={"order_id": order.id, "provider_ref": tx.provider_ref, "provider_status": result.provider_status, "mapped": result.status},
    )
    tx.provider_status = result.provider_status
    tx.result_code = result.result_code
    tx.raw = {**(tx.raw or {}), **(result.raw or {})}
    if result.status == "succeeded":
        complete_order(db, order, tx)
        return {
            "ok": True,
            "status": order.status,
            "transaction_status": tx.status,
            "message_ka": "სტატუსი გადამოწმდა: გადახდა წარმატებულია.",
            "sandbox": tx.is_sandbox,
        }
    if result.status == "failed":
        tx.status = "failed"
        order.status = "failed"
        order.failure_reason = result.result_code or "payment_failed"
        db.commit()
        return {
            "ok": False,
            "status": order.status,
            "transaction_status": tx.status,
            "message_ka": "სტატუსი გადამოწმდა: გადახდა ვერ შესრულდა.",
        }
    tx.status = "unknown" if result.status == "unknown" else "processing"
    order.status = "unknown" if result.status == "unknown" else "processing"
    db.commit()
    return {
        "ok": False,
        "status": order.status,
        "transaction_status": tx.status,
        "message_ka": "სტატუსი კვლავ გაურკვეველია — ხელახალი გადახდა აკრძალულია.",
    }


def transaction_payload(tx: Transaction) -> dict[str, Any]:
    return {
        "id": tx.id,
        "order_id": tx.order_id,
        "provider": tx.provider,
        "provider_ref": tx.provider_ref,
        "status": tx.status,
        "provider_status": tx.provider_status,
        "result_code": tx.result_code,
        "amount": money(tx.amount),
        "currency": tx.currency,
        "is_sandbox": tx.is_sandbox,
        "redirect_url": (tx.raw or {}).get("redirect_url"),
        "created_at": iso(tx.created_at),
        "updated_at": iso(tx.updated_at),
    }


def order_payload(db: Session, order: Order) -> dict[str, Any]:
    from ..models import AgentRun, OrderIssue, Refund

    txs = list(db.scalars(select(Transaction).where(Transaction.order_id == order.id).order_by(Transaction.created_at)))
    tracking = list(
        db.scalars(select(TrackingEvent).where(TrackingEvent.order_id == order.id).order_by(TrackingEvent.occurred_at))
    )
    issues = list(db.scalars(select(OrderIssue).where(OrderIssue.order_id == order.id).order_by(OrderIssue.detected_at)))
    refunds = list(db.scalars(select(Refund).where(Refund.order_id == order.id).order_by(Refund.created_at)))
    return {
        "id": order.id,
        "run_id": order.run_id,
        "basket_id": order.basket_id,
        "status": order.status,
        "approval_status": order.approval_status,
        "approval_reasons": order.approval_reasons or [],
        "approved_by": order.approved_by,
        "approved_at": iso(order.approved_at),
        "approval_note": order.approval_note,
        "merchant_ids": order.merchant_ids or [],
        "items": _order_items_payload(db, order),
        "items_total": money(order.items_total),
        "delivery_total": money(order.delivery_total),
        "total": money(order.total),
        "currency": order.currency,
        "explanation_ka": order.explanation_ka,
        "failure_reason": order.failure_reason,
        "recovery_count": order.recovery_count,
        "recovery_notes": order.recovery_notes or [],
        "firewall_summary": order.firewall_summary or {},
        "transactions": [transaction_payload(tx) for tx in txs],
        "tracking": [
            {
                "code": t.code,
                "description_ka": t.description_ka,
                "verified": t.verified,
                "occurred_at": iso(t.occurred_at),
            }
            for t in tracking
        ],
        "issues": [
            {
                "id": i.id,
                "kind": i.kind,
                "source": i.source,
                "status": i.status,
                "confidence": i.confidence,
                "description_ka": i.description_ka,
                "evidence": i.evidence or {},
                "detected_at": iso(i.detected_at),
            }
            for i in issues
        ],
        "refunds": refunds_payload(refunds),
        "sandbox": True,
        "created_at": iso(order.created_at),
        "updated_at": iso(order.updated_at),
        "completed_at": iso(order.completed_at),
    }


def refunds_payload(refunds: list) -> list[dict[str, Any]]:
    return [
        {
            "id": r.id,
            "amount": money(r.amount),
            "currency": r.currency,
            "status": r.status,
            "reason": r.reason,
            "is_sandbox": r.is_sandbox,
            "evidence": r.evidence or {},
            "dispute_package": r.dispute_package or {},
            "provider_ref": r.provider_ref,
            "created_at": iso(r.created_at),
            "confirmed_at": iso(r.confirmed_at),
        }
        for r in refunds
    ]
