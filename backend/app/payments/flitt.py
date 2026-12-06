"""Hosted checkout restricted to Flitt's documented public test merchant."""
import hashlib
import hmac
from urllib.parse import urlparse

import httpx
from sqlalchemy import select

from ..models import Transaction
from .base import PaymentProvider, PaymentResult, RefundResult, PaymentError

MERCHANT = 1549901
BASE = "https://pay.flitt.com"

def signature(params):
    values = ["test"] + [str(params[k]) for k in sorted(params)
                         if k not in ("signature", "response_signature_string")
                         and params[k] is not None and params[k] != ""]
    return hashlib.sha1("|".join(values).encode()).hexdigest()

def request(path, params):
    params = {**params, "merchant_id": MERCHANT}
    params["signature"] = signature(params)
    response = httpx.post(BASE + path, json={"request": params}, timeout=25, follow_redirects=False)
    response.raise_for_status()
    data = response.json()["response"]
    if data.get("response_status") != "success":
        raise PaymentError("Flitt rejected request: " + str(data.get("error_code", "unknown")))
    return data

class FlittProvider(PaymentProvider):
    name = "flitt"

    def pay(self, order, mandate, provider_ref):
        data = request("/api/checkout/url", {"order_id": provider_ref,
            "amount": int(order.total * 100), "currency": "GEL",
            "order_desc": "GFM sandbox purchase"})
        url = data.get("checkout_url", "")
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.netloc != "pay.flitt.com":
            raise PaymentError("Unexpected checkout URL")
        return PaymentResult(status="processing", provider_ref=provider_ref,
                             provider_status="checkout_created", redirect_url=url, provider="flitt")

    def get_status(self, provider_ref):
        tx = self.db.scalar(select(Transaction).where(Transaction.provider == "flitt",
                                                       Transaction.provider_ref == provider_ref))
        if not tx:
            raise PaymentError("Unknown Flitt transaction")
        try:
            data = request("/api/status", {"order_id": provider_ref})
            valid = hmac.compare_digest(str(data.get("signature", "")), signature(data))
            valid = valid and str(data.get("merchant_id")) == str(MERCHANT)
            valid = valid and data.get("order_id") == provider_ref and data.get("currency") == tx.currency
            valid = valid and int(data.get("amount", -1)) == int(tx.amount * 100)
            status = str(data.get("order_status", "unknown"))
            if not valid:
                status = "unknown"
            mapped = {"approved": "succeeded", "declined": "failed", "expired": "failed",
                      "created": "processing", "processing": "processing"}.get(status, "unknown")
            return PaymentResult(status=mapped, provider_ref=provider_ref, provider_status=status, provider="flitt")
        except Exception:
            return PaymentResult(status="unknown", provider_ref=provider_ref, provider_status="verification_failed", provider="flitt")

    def refund(self, provider_ref, amount, reason):
        return RefundResult(status="failed", provider_ref=provider_ref,
                            raw={"message": "Flitt refunds not implemented"})
