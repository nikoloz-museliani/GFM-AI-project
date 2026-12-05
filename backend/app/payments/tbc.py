"""TBC E-Commerce (TBC Checkout) adapter.

Implemented strictly against the PUBLIC documentation:
  POST /v1/tpay/access-token
  POST /v1/tpay/payments
  GET  /v1/tpay/payments/{payId}
  POST /v1/tpay/payments/{payId}/cancel

References (retrieved 2026-12-05):
  https://developers.tbcbank.ge/reference/post_v1-tpay-payments.md
  https://developers.tbcbank.ge/reference/get_v1-tpay-payments-payid.md
  https://developers.tbcbank.ge/docs/checkout-api-overview.md

The provider is DISABLED unless TBC_ENABLED + base URL + apikey + merchant
client_id/client_secret are configured. This is a redirect checkout flow:
the agent cannot type card data, and this MVP does not claim it can.
"""
from __future__ import annotations

from typing import Any

import httpx
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Order, PaymentMandate
from .base import (
    InstallmentOffer,
    PaymentError,
    PaymentProvider,
    PaymentResult,
    ProviderNotConfigured,
    RefundResult,
)

STATUS_MAP = {
    "Created": "processing",
    "Processing": "processing",
    "WaitingConfirm": "processing",
    "Succeeded": "succeeded",
    "Failed": "failed",
    "Expired": "failed",
    "CancelPaymentProcessing": "processing",
    "PaymentCompletionProcessing": "processing",
    "Returned": "succeeded",
    "PartialReturned": "succeeded",
}


class TBCPaymentProvider(PaymentProvider):
    name = "tbc"

    def __init__(self, db: Session):
        super().__init__(db)
        self._token: str | None = None

    def _require_config(self) -> None:
        if not settings.tbc_configured:
            raise ProviderNotConfigured(
                "TBC Checkout is not configured. Set TBC_ENABLED, TBC_API_BASE_URL, TBC_APIKEY, "
                "TBC_CLIENT_ID and TBC_CLIENT_SECRET in .env (sandbox merchant credentials)."
            )

    def _headers(self) -> dict[str, str]:
        token = self._access_token()
        return {
            "apikey": settings.tbc_apikey,
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

    def _access_token(self) -> str:
        self._require_config()
        if self._token:
            return self._token
        with httpx.Client(timeout=settings.tbc_timeout_seconds) as client:
            response = client.post(
                f"{settings.tbc_api_base_url.rstrip('/')}/v1/tpay/access-token",
                data={"client_id": settings.tbc_client_id, "client_secret": settings.tbc_client_secret},
            )
        if response.status_code >= 400:
            raise PaymentError(f"TBC access-token failed: HTTP {response.status_code}")
        data = response.json()
        token = data.get("access_token") or data.get("accessToken")
        if not token:
            raise PaymentError("TBC access-token response did not contain access_token")
        self._token = token
        return token

    def pay(self, order: Order, mandate: PaymentMandate, provider_ref: str = "") -> PaymentResult:
        self._require_config()
        payload = {
            "amount": {
                "currency": "GEL",
                "total": float(order.total),
                "subtotal": float(order.items_total),
                "tax": 0,
                "shipping": float(order.delivery_total),
            },
            "returnurl": settings.tbc_return_url,
            "callbackUrl": settings.payment_callback_url.replace("/mock", "/tbc"),
            "language": "KA",
            "merchantPaymentId": order.id,
            "description": "FAMILY AI order",
            "methods": [5, 7],  # Pan + Internet Bank Login (documented method codes)
        }
        with httpx.Client(timeout=settings.tbc_timeout_seconds) as client:
            response = client.post(
                f"{settings.tbc_api_base_url.rstrip('/')}/v1/tpay/payments",
                headers=self._headers(),
                json=payload,
            )
        if response.status_code >= 400:
            raise PaymentError(f"TBC create payment failed: HTTP {response.status_code}")
        data = response.json()
        pay_id = data.get("payId", "")
        status = data.get("status", "Created")
        links = data.get("links") or []
        redirect = next((link.get("uri") for link in links if link.get("rel") == "approval_url"), None)
        return PaymentResult(
            status=STATUS_MAP.get(status, "processing"),
            provider_ref=pay_id,
            provider_status=status,
            result_code=str(data.get("resultCode") or ""),
            raw={"sandbox": settings.environment != "production", "status": status, "payId": pay_id},
            redirect_url=redirect,
            is_sandbox=True,
            provider="tbc",
        )

    def get_status(self, provider_ref: str) -> PaymentResult:
        self._require_config()
        with httpx.Client(timeout=settings.tbc_timeout_seconds) as client:
            response = client.get(
                f"{settings.tbc_api_base_url.rstrip('/')}/v1/tpay/payments/{provider_ref}",
                headers=self._headers(),
            )
        if response.status_code >= 400:
            # An explicit error is not a success and must not trigger a retry.
            return PaymentResult(
                status="unknown",
                provider_ref=provider_ref,
                provider_status=f"HTTP_{response.status_code}",
                result_code="status_lookup_failed",
                raw={"error": True},
                provider="tbc",
            )
        data = response.json()
        status = data.get("status", "")
        return PaymentResult(
            status=STATUS_MAP.get(status, "unknown"),
            provider_ref=provider_ref,
            provider_status=status,
            result_code=str(data.get("resultCode") or ""),
            raw={"status": status, "amount": data.get("amount"), "returnedAmount": data.get("returnedAmount")},
            provider="tbc",
        )

    def refund(self, provider_ref: str, amount: float, reason: str) -> RefundResult:
        """Documented cancel endpoint, not a general refund API.

        Docs note partial cancel restrictions; this MVP attempts a cancel only and
        reports the provider response. No refund is ever assumed confirmed.
        """
        self._require_config()
        with httpx.Client(timeout=settings.tbc_timeout_seconds) as client:
            response = client.post(
                f"{settings.tbc_api_base_url.rstrip('/')}/v1/tpay/payments/{provider_ref}/cancel",
                headers=self._headers(),
                json={},
            )
        if response.status_code >= 400:
            return RefundResult(
                status="failed",
                provider_ref="",
                raw={"http_status": response.status_code, "sandbox": True, "limit": "cancel endpoint only"},
                is_sandbox=True,
            )
        data = response.json() if response.content else {}
        return RefundResult(
            status="pending",
            provider_ref=provider_ref,
            raw={"cancel_response": data, "sandbox": True, "note": "Verify final status via GET payment details."},
            is_sandbox=True,
        )

    def installment_offers(self, amount: float) -> list[InstallmentOffer]:
        # No installment campaign API is documented for checkout installments here.
        return []
