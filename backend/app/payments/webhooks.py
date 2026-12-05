"""Signed mock-provider webhook and TBC callback verification."""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Order, Transaction, WebhookEvent
from ..payments.base import ProviderNotConfigured
from ..payments.mock import verify_webhook
from ..payments.tbc import STATUS_MAP, TBCPaymentProvider
from ..services import audit
from ..services.common import D, money
from ..services.orders import complete_order


class WebhookError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = message


def _apply_status(db: Session, tx: Transaction, status: str, raw: dict[str, Any]) -> str:
    order = db.get(Order, tx.order_id)
    if not order:
        raise WebhookError(404, "order_not_found")
    if tx.status in ("succeeded",) and status == "failed":
        # Never downgrade a confirmed payment from a late/duplicate event.
        audit.log(
            db,
            family_id=order.family_id,
            actor="webhook",
            actor_type="provider",
            action="webhook_ignored_invalid_transition",
            rule="webhook",
            result="block",
            detail={"transaction_id": tx.id, "current": tx.status, "incoming": status},
        )
        db.commit()
        return "ignored"
    tx.provider_status = status
    tx.raw = {**(tx.raw or {}), "webhook": raw}
    if status in ("succeeded", "approved"):
        complete_order(db, order, tx)
        return "succeeded"
    if status in ("failed", "declined"):
        tx.status = "failed"
        order.status = "failed"
        order.failure_reason = "webhook_failed"
        db.commit()
        return "failed"
    if status in ("refunded", "returned"):
        tx.status = "refunded"
        order.status = "refunded"
        db.commit()
        return "refunded"
    return "ignored"


def process_mock_webhook(db: Session, raw_body: bytes, signature: str, secret: str) -> dict[str, Any]:
    if not verify_webhook(raw_body, signature, secret):
        audit.log(
            db,
            family_id=None,
            actor="webhook",
            actor_type="provider",
            action="webhook_signature_invalid",
            rule="webhook_signature",
            result="block",
            detail={"provider": "mock"},
        )
        db.commit()
        raise WebhookError(401, "invalid_signature")
    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise WebhookError(400, "invalid_json") from exc

    event_id = str(payload.get("event_id", ""))
    if not event_id:
        raise WebhookError(400, "missing_event_id")
    if db.get(WebhookEvent, event_id):
        audit.log(
            db,
            family_id=None,
            actor="webhook",
            actor_type="provider",
            action="webhook_duplicate_ignored",
            rule="webhook_idempotency",
            result="info",
            detail={"event_id": event_id},
        )
        db.commit()
        return {"ok": True, "duplicate": True}

    tx = db.scalar(select(Transaction).where(Transaction.provider_ref == str(payload.get("transaction_ref", ""))))
    if not tx:
        raise WebhookError(404, "transaction_not_found")
    order = db.get(Order, tx.order_id)
    amount = D(payload.get("amount", 0))
    if abs(amount - D(tx.amount)) > D("0.01"):
        audit.log(
            db,
            family_id=order.family_id if order else None,
            actor="webhook",
            actor_type="provider",
            action="webhook_amount_mismatch",
            rule="webhook_amount",
            result="block",
            detail={"event_id": event_id, "expected": float(tx.amount), "received": float(amount)},
        )
        db.commit()
        raise WebhookError(400, "amount_mismatch")

    db.add(WebhookEvent(id=event_id, provider="mock", payload=payload))
    result = _apply_status(db, tx, str(payload.get("status", "")).lower(), payload)
    audit.log(
        db,
        family_id=order.family_id if order else None,
        actor="webhook",
        actor_type="provider",
        action="webhook_processed",
        rule="webhook",
        result="allow" if result == "succeeded" else "info",
        detail={"event_id": event_id, "transaction_id": tx.id, "status": result, "sandbox": True},
    )
    db.commit()
    return {"ok": True, "status": result, "duplicate": False}


def process_tbc_callback(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    pay_id = payload.get("PaymentId") or payload.get("paymentId") or payload.get("payId")
    if not pay_id:
        raise WebhookError(400, "missing_payment_id")
    tx = db.scalar(select(Transaction).where(Transaction.provider_ref == str(pay_id), Transaction.provider == "tbc"))
    if not tx:
        raise WebhookError(404, "transaction_not_found")
    try:
        provider = TBCPaymentProvider(db)
        status = provider.get_status(str(pay_id))
    except ProviderNotConfigured as exc:
        raise WebhookError(503, str(exc)) from exc
    if status.status == "unknown":
        audit.log(
            db,
            family_id=db.get(Order, tx.order_id).family_id,
            actor="webhook",
            actor_type="provider",
            action="tbc_callback_unverified",
            rule="webhook_verification",
            result="flag",
            detail={"payId": pay_id, "provider_status": status.provider_status},
        )
        db.commit()
        return {"ok": True, "verified": False, "status": "unknown"}
    result = _apply_status(db, tx, status.status, status.raw)
    audit.log(
        db,
        family_id=db.get(Order, tx.order_id).family_id,
        actor="webhook",
        actor_type="provider",
        action="tbc_callback_verified",
        rule="webhook_verification",
        result="allow" if result == "succeeded" else "info",
        detail={"payId": pay_id, "status": status.provider_status, "mapped": status.status},
    )
    db.commit()
    return {"ok": True, "verified": True, "status": result}
