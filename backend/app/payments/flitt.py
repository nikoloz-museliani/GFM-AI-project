"""Flitt public test merchant only. Never accepts real card details."""
import hashlib
import hmac
import uuid
from urllib.parse import urlparse
from threading import RLock

import httpx
from sqlalchemy import select

from ..config import settings
from ..models import Transaction
from .base import PaymentProvider, PaymentResult, RefundResult, PaymentError

MERCHANT = 1549901
BASE = "https://pay.flitt.com"
# Local single-process demo only: secrets never enter DB, API responses or AI prompts.
_lock = RLock()
_cards = {}
_pending = {}

def require_demo():
    if not (settings.flitt_enabled and settings.demo_mode and settings.environment == "local"):
        raise PaymentError("Flitt test merchant is disabled")

def signature(params):
    values = ["test"] + [str(params[k]) for k in sorted(params)
                         if k not in ("signature", "response_signature_string")
                         and params[k] is not None and params[k] != ""]
    return hashlib.sha1("|".join(values).encode()).hexdigest()

def request(path, params):
    require_demo()
    params = {**params, "merchant_id": MERCHANT}
    params["signature"] = signature(params)
    response = httpx.post(BASE + path, json={"request": params}, timeout=25, follow_redirects=False)
    response.raise_for_status()
    data = response.json()["response"]
    if data.get("response_status") != "success":
        raise PaymentError("Flitt rejected request")
    return data

def checkout_url(data):
    url = data.get("checkout_url", "")
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.netloc != "pay.flitt.com":
        raise PaymentError("Unexpected checkout URL")
    return url

def verified_status(data, ref, amount, currency):
    try:
        if not hmac.compare_digest(str(data.get("signature", "")), signature(data)):
            return "unknown"
        if str(data.get("merchant_id")) != str(MERCHANT) or data.get("order_id") != ref:
            return "unknown"
        if data.get("currency") != currency or int(data.get("amount", -1)) != amount:
            return "unknown"
        status = str(data.get("order_status", "unknown"))
        if status == "approved" and (int(data.get("actual_amount", -1)) != amount or data.get("actual_currency") != currency):
            return "unknown"
        return status
    except (ValueError, TypeError):
        return "unknown"

def card_ready(family_id):
    with _lock:
        return family_id in _cards

def card_state(family_id):
    with _lock:
        return {"connected": family_id in _cards, "pending": family_id in _pending,
                "enabled": settings.flitt_enabled}

def connect_card(family_id, owner_id):
    require_demo()
    with _lock:
        if family_id in _cards:
            raise PaymentError("Disconnect existing card first")
        ref = "gfm_verify_" + uuid.uuid4().hex
        data = request("/api/checkout/url", {"order_id": ref, "amount": 100,
                       "currency": "GEL", "order_desc": "GFM test card verification",
                       "verification": "Y", "required_rectoken": "Y"})
        url = checkout_url(data)
        _pending[family_id] = (ref, owner_id)
        return {"checkout_url": url}

def confirm_card(family_id, owner_id):
    require_demo()
    with _lock:
        pending = _pending.get(family_id)
        if not pending or pending[1] != owner_id:
            raise PaymentError("No pending verification")
        data = request("/api/status/order_id", {"order_id": pending[0], "version": "1.0.1"})
        # Card verification may be reversed: validate the verification result rather
        # than treating it as a normal paid shopping order.
        valid = hmac.compare_digest(str(data.get("signature", "")), signature(data))
        valid = valid and str(data.get("merchant_id")) == str(MERCHANT)
        valid = valid and data.get("order_id") == pending[0] and data.get("currency") == "GEL"
        valid = valid and str(data.get("amount")) == "100"
        token = data.get("rectoken")
        if valid and data.get("order_status") == "approved" and isinstance(token, str) and 20 <= len(token) <= 128:
            _cards[family_id] = (owner_id, token)
            _pending.pop(family_id, None)
        return card_state(family_id)

def disconnect_card(family_id):
    with _lock:
        _cards.pop(family_id, None)
        _pending.pop(family_id, None)

class FlittProvider(PaymentProvider):
    name = "flitt"

    def pay(self, order, mandate, provider_ref):
        require_demo()
        from ..models import FamilyMember
        from ..services.family import get_policy
        with _lock:
            saved = _cards.get(order.family_id)
            if not saved:
                raise PaymentError("Connect a test card in Family first")
            owner_id, token = saved
            owner = self.db.scalar(select(FamilyMember).where(FamilyMember.family_id == order.family_id,
                FamilyMember.user_id == owner_id, FamilyMember.role == "owner"))
            if not owner or not mandate:
                raise PaymentError("Missing owner or mandate")
            policy = get_policy(self.db, order.family_id)
            if not policy.auto_execute and order.approval_status != "approved":
                raise PaymentError("Automatic payment disabled")
            data = request("/api/recurring/", {"order_id": provider_ref,
                "amount": int(order.total * 100), "currency": "GEL",
                "order_desc": "GFM sandbox purchase", "rectoken": token})
            return self._result(data, provider_ref, int(order.total * 100), order.currency)

    def _result(self, data, ref, amount, currency):
        status = verified_status(data, ref, amount, currency)
        mapped = {"approved": "succeeded", "declined": "failed", "expired": "failed",
                  "created": "processing", "processing": "processing"}.get(status, "unknown")
        return PaymentResult(status=mapped, provider_ref=ref, provider_status=status, provider="flitt")

    def get_status(self, provider_ref):
        tx = self.db.scalar(select(Transaction).where(Transaction.provider == "flitt",
                                                       Transaction.provider_ref == provider_ref))
        if not tx:
            raise PaymentError("Unknown Flitt transaction")
        try:
            data = request("/api/status/order_id", {"order_id": provider_ref, "version": "1.0.1"})
            return self._result(data, provider_ref, int(tx.amount * 100), tx.currency)
        except Exception:
            return PaymentResult(status="unknown", provider_ref=provider_ref, provider_status="verification_failed", provider="flitt")

    def refund(self, provider_ref, amount, reason):
        return RefundResult(status="failed", provider_ref=provider_ref,
                            raw={"message": "Flitt refunds not implemented"})
