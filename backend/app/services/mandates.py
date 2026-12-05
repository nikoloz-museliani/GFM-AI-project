"""Payment mandates (AP2-INSPIRED, not official AP2 compliance).

A mandate is created by backend code after the firewall run, scoped to one
family, one order, explicit merchants/categories, a max amount and a short
expiry. The agent can never create, widen or approve a mandate.
"""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import BasketItem, FamilyMember, Order, PaymentMandate, utcnow
from .audit import log
from .common import D, money


def create_mandate(
    db: Session,
    *,
    user_id: str,
    family_id: str,
    order_id: str,
    total: Decimal,
    merchant_ids: list[str],
    categories: list[str],
    expires_days: int,
    requires_approval: bool,
    idempotency_key: str,
) -> PaymentMandate:
    mandate = PaymentMandate(
        user_id=user_id,
        family_id=family_id,
        order_id=order_id,
        merchant_ids=merchant_ids,
        max_amount=money(total),
        currency="GEL",
        allowed_categories=categories,
        expires_at=utcnow() + timedelta(days=expires_days),
        approval_status="pending" if requires_approval else "approved",
        idempotency_key=idempotency_key,
        approved_at=None if requires_approval else utcnow(),
    )
    db.add(mandate)
    db.flush()
    log(
        db,
        family_id=family_id,
        actor="mandate_service",
        actor_type="system",
        action="mandate_created",
        rule="payment_mandate",
        result="info",
        detail={
            "mandate_id": mandate.id,
            "order_id": order_id,
            "max_amount": float(total),
            "merchant_ids": merchant_ids,
            "expires_at": mandate.expires_at.isoformat(),
            "approval_status": mandate.approval_status,
            "note": "AP2-inspired local mandate; not official AP2 compliance.",
        },
    )
    return mandate


def widen_after_recovery(db: Session, mandate: PaymentMandate, order: Order, basket_items: list[BasketItem]) -> None:
    categories = sorted({item.category for item in basket_items})
    mandate.max_amount = money(order.total)
    mandate.merchant_ids = order.merchant_ids
    mandate.allowed_categories = categories
    mandate.approval_status = "pending"
    mandate.approved_at = None
    mandate.expires_at = utcnow() + timedelta(days=7)
    db.flush()
    log(
        db,
        family_id=order.family_id,
        actor="mandate_service",
        actor_type="system",
        action="mandate_reissued_after_recovery",
        rule="payment_mandate",
        result="info",
        detail={"mandate_id": mandate.id, "order_id": order.id, "max_amount": float(mandate.max_amount)},
    )


def can_approve(db: Session, family_id: str, user_id: str) -> bool:
    member = db.scalar(
        select(FamilyMember).where(FamilyMember.family_id == family_id, FamilyMember.user_id == user_id)
    )
    return bool(member and member.can_approve)


def approve_order(
    db: Session,
    order: Order,
    *,
    approver_id: str,
    expected_total: Decimal | None = None,
    basket_id: str | None = None,
    note: str = "",
) -> dict[str, Any]:
    if not can_approve(db, order.family_id, approver_id):
        return {"ok": False, "error": "not_authorized", "message_ka": "ამ მომხმარებელს დამტკიცების უფლება არ აქვს."}
    if order.status != "awaiting_approval":
        return {"ok": False, "error": "not_awaiting_approval", "message_ka": "შეკვეთა დამტკიცებას არ ელოდება."}
    if expected_total is not None and D(expected_total) != D(order.total):
        return {
            "ok": False,
            "error": "basket_changed",
            "message_ka": "კალათის თანხა შეიცვალა — გადაამოწმეთ და თავიდან დაამტკიცეთ.",
        }
    if basket_id and order.basket_id != basket_id:
        return {"ok": False, "error": "basket_changed", "message_ka": "კალათა შეიცვალა — დამტკიცება აღარ ვრცელდება."}

    order.approval_status = "approved"
    order.approved_by = approver_id
    order.approved_at = utcnow()
    order.approval_note = note
    order.status = "approved"
    if order.mandate_id:
        mandate = db.get(PaymentMandate, order.mandate_id)
        if mandate:
            mandate.approval_status = "approved"
            mandate.approved_at = utcnow()
    log(
        db,
        family_id=order.family_id,
        actor=approver_id,
        actor_type="user",
        action="human_approval",
        rule="hitl",
        result="allow",
        detail={
            "order_id": order.id,
            "basket_id": order.basket_id,
            "approved_total": float(order.total),
            "basket_hash": f"{order.basket_id}:{order.total}",
            "note": note,
        },
    )
    db.commit()
    return {"ok": True, "order_id": order.id, "status": order.status, "total": money(order.total)}


def reject_order(db: Session, order: Order, *, approver_id: str, note: str = "") -> dict[str, Any]:
    if not can_approve(db, order.family_id, approver_id):
        return {"ok": False, "error": "not_authorized", "message_ka": "ამ მომხმარებელს დამტკიცების უფლება არ აქვს."}
    if order.status != "awaiting_approval":
        return {"ok": False, "error": "not_awaiting_approval", "message_ka": "შეკვეთა დამტკიცებას არ ელოდება."}
    order.approval_status = "rejected"
    order.status = "cancelled"
    order.failure_reason = "rejected_by_human"
    if order.mandate_id:
        mandate = db.get(PaymentMandate, order.mandate_id)
        if mandate:
            mandate.approval_status = "rejected"
    log(
        db,
        family_id=order.family_id,
        actor=approver_id,
        actor_type="user",
        action="human_rejection",
        rule="hitl",
        result="block",
        detail={"order_id": order.id, "note": note},
    )
    db.commit()
    return {"ok": True, "order_id": order.id, "status": order.status}


def expire_stale_mandates(db: Session) -> int:
    now = utcnow()
    rows = db.scalars(
        select(PaymentMandate).where(
            PaymentMandate.approval_status == "pending", PaymentMandate.expires_at < now
        )
    ).all()
    for mandate in rows:
        mandate.approval_status = "expired"
        if mandate.order_id:
            order = db.get(Order, mandate.order_id)
            if order and order.status == "awaiting_approval":
                order.status = "failed"
                order.failure_reason = "mandate_expired"
    if rows:
        db.commit()
    return len(rows)
