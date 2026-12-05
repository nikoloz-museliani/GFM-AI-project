"""Mock payment provider — fully working, deterministic, sandbox only.

Failure injection is deliberate and one-shot per order (order.recovery_count == 0)
so a demo recovery can complete instead of looping forever.
"""
from __future__ import annotations

import hmac
import hashlib
import json
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Order, PaymentMandate, Transaction, utcnow
from ..services import demo
from .base import InstallmentOffer, PaymentProvider, PaymentResult, RefundResult


class MockPaymentProvider(PaymentProvider):
    name = "mock"

    def pay(self, order: Order, mandate: PaymentMandate, provider_ref: str = "") -> PaymentResult:
        provider_ref = provider_ref or f"mock_{uuid.uuid4().hex[:12]}"
        first_attempt = order.recovery_count == 0
        flags = demo.all_flags(self.db)

        if first_attempt and flags.get("payment_declined"):
            return PaymentResult(
                status="failed",
                provider_ref=provider_ref,
                provider_status="Failed",
                result_code="decline_not_sufficient_funds",
                raw={"sandbox": True, "injected": "payment_declined"},
                provider="mock",
            )
        if first_attempt and flags.get("payment_timeout"):
            return PaymentResult(
                status="unknown",
                provider_ref=provider_ref,
                provider_status="Processing",
                result_code="timeout",
                raw={"sandbox": True, "injected": "payment_timeout"},
                provider="mock",
            )
        return PaymentResult(
            status="succeeded",
            provider_ref=provider_ref,
            provider_status="Succeeded",
            result_code="approved",
            raw={"sandbox": True, "approved_amount": float(order.total)},
            provider="mock",
        )

    def get_status(self, provider_ref: str) -> PaymentResult:
        tx = self.db.scalar(select(Transaction).where(Transaction.provider_ref == provider_ref))
        if not tx:
            return PaymentResult(
                status="unknown", provider_ref=provider_ref, provider_status="NotFound", result_code="not_found", provider="mock"
            )
        if tx.status == "succeeded":
            return PaymentResult("succeeded", provider_ref, "Succeeded", "approved", tx.raw or {}, provider="mock")
        if tx.status == "refunded":
            return PaymentResult("succeeded", provider_ref, "Returned", "refunded", tx.raw or {}, provider="mock")
        if tx.status == "failed":
            return PaymentResult("failed", provider_ref, "Failed", tx.result_code or "declined", tx.raw or {}, provider="mock")
        # Unknown / processing: resolve deterministically from the demo flag.
        flags = demo.all_flags(self.db)
        resolved = "succeeded" if flags.get("payment_unknown_result") else "failed"
        return PaymentResult(
            status=resolved,
            provider_ref=provider_ref,
            provider_status="Succeeded" if resolved == "succeeded" else "Failed",
            result_code="approved" if resolved == "succeeded" else "decline_general",
            raw={"sandbox": True, "resolved_from": "unknown_status_verification"},
            provider="mock",
        )

    def refund(self, provider_ref: str, amount: float, reason: str) -> RefundResult:
        # Sandbox refund: the mock provider confirms explicitly. Never assume success.
        return RefundResult(
            status="confirmed",
            provider_ref=f"mock_rf_{uuid.uuid4().hex[:10]}",
            raw={"sandbox": True, "amount": round(amount, 2), "reason": reason, "original_payment": provider_ref},
            is_sandbox=True,
        )

    def installment_offers(self, amount: float) -> list[InstallmentOffer]:
        if amount < 50:
            return []
        return [
            InstallmentOffer(
                months=3,
                monthly_amount=round(amount / 3, 2),
                total_amount=round(amount, 2),
                annual_rate_pct=0.0,
                provider="mock",
                note="Proposed TBC split/installment-style sandbox offer. Consent required; not activated automatically.",
            ),
            InstallmentOffer(
                months=6,
                monthly_amount=round(amount / 6, 2),
                total_amount=round(amount * 1.03, 2),
                annual_rate_pct=6.0,
                provider="mock",
                note="Proposed sandbox installment. Subject to provider approval — never assumed.",
            ),
        ]

    def split_payment(self, amount: float) -> dict[str, Any]:
        return {
            "type": "split_payment",
            "note": "Split payment divides one purchase between payers immediately. It is not financing.",
            "amount": round(amount, 2),
            "shares": [round(amount / 2, 2), round(amount / 2, 2)],
            "provider": "mock",
            "is_sandbox": True,
        }


def sign_webhook(payload: dict[str, Any], secret: str) -> str:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


def verify_webhook(raw_body: bytes, signature: str, secret: str) -> bool:
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return bool(signature) and hmac.compare_digest(expected, signature)


def build_callback_payload(tx: Transaction, status: str, event_id: str | None = None) -> dict[str, Any]:
    return {
        "event_id": event_id or f"evt_{uuid.uuid4().hex[:14]}",
        "provider": "mock",
        "transaction_ref": tx.provider_ref,
        "status": status,
        "amount": float(tx.amount),
        "currency": tx.currency,
        "occurred_at": utcnow().isoformat(),
        "sandbox": True,
    }
