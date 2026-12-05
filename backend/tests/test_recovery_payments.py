from __future__ import annotations

import hashlib
import hmac
import json
import os

from tests.helpers import WEEKLY_MESSAGE, approve, run_agent

SECRET = os.environ["MOCK_WEBHOOK_SECRET"]


def _set_flag(client, key: str, enabled: bool) -> None:
    response = client.put(f"/api/demo/flags/{key}", json={"enabled": enabled})
    assert response.status_code == 200, response.text


def test_recovery_rebuilds_basket_and_reruns_firewall(client):
    for flag in ("out_of_stock", "price_changed", "merchant_unavailable"):
        _set_flag(client, flag, True)

    run = run_agent(client, WEEKLY_MESSAGE)
    first = approve(client, run)
    execution = first["execution"]
    assert execution["ok"] is True
    assert execution["recovered"] is True
    assert execution["requires_approval"] is True
    assert execution["status"] == "awaiting_approval"
    assert execution["new_total"] > 0
    assert first["order"]["recovery_count"] == 1

    for flag in ("out_of_stock", "price_changed", "merchant_unavailable"):
        _set_flag(client, flag, False)

    second = approve(client, run, basket_id=execution["new_basket_id"], total=execution["new_total"])
    assert second["execution"]["ok"] is True
    assert second["execution"]["status"] == "completed"
    assert second["order"]["status"] == "completed"
    assert second["order"]["transactions"][0]["status"] == "succeeded"


def test_declined_payment_drops_optional_items_and_retries_after_approval(client):
    _set_flag(client, "payment_declined", True)
    run = run_agent(client, WEEKLY_MESSAGE)
    first = approve(client, run)
    execution = first["execution"]
    assert execution["recovered"] is True
    assert "decline_detected" in execution["actions"]
    assert execution["new_total"] > 0
    assert first["order"]["status"] == "awaiting_approval"

    _set_flag(client, "payment_declined", False)
    second = approve(client, run, basket_id=execution["new_basket_id"], total=execution["new_total"])
    assert second["execution"]["ok"] is True
    assert second["order"]["status"] == "completed"


def test_unknown_payment_must_be_verified_not_retried(client):
    _set_flag(client, "payment_timeout", True)
    run = run_agent(client, WEEKLY_MESSAGE)
    order_id = run["order_id"]
    first = approve(client, run)
    assert first["execution"]["requires_verification"] is True
    assert first["execution"]["status"] == "unknown"
    assert first["order"]["status"] == "unknown"

    retry = client.post(f"/api/orders/{order_id}/pay", json={"provider": "mock"})
    assert retry.status_code == 200
    assert retry.json()["execution"]["requires_verification"] is True
    assert len(retry.json()["order"]["transactions"]) == 1

    verified = client.post(f"/api/orders/{order_id}/verify-status")
    assert verified.status_code == 200
    assert verified.json()["verification"]["ok"] is True
    assert verified.json()["order"]["status"] == "completed"
    assert len(verified.json()["order"]["transactions"]) == 1


def test_signed_webhook_is_idempotent_and_verifies_amount(client):
    run = run_agent(client, WEEKLY_MESSAGE)
    order_id = run["order_id"]
    approve(client, run)
    tx = client.get(f"/api/orders/{order_id}").json()["transactions"][0]

    payload = {
        "event_id": "evt_test_refund_1",
        "provider": "mock",
        "transaction_ref": tx["provider_ref"],
        "status": "refunded",
        "amount": tx["amount"],
        "currency": "GEL",
        "sandbox": True,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")

    bad = client.post(
        "/api/webhooks/payments/mock",
        content=raw,
        headers={"x-mock-signature": "sha256=deadbeef", "content-type": "application/json"},
    )
    assert bad.status_code == 401

    signature = "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()
    good = client.post(
        "/api/webhooks/payments/mock",
        content=raw,
        headers={"x-mock-signature": signature, "content-type": "application/json"},
    )
    assert good.status_code == 200, good.text
    assert good.json()["duplicate"] is False
    assert good.json()["status"] == "refunded"

    duplicate = client.post(
        "/api/webhooks/payments/mock",
        content=raw,
        headers={"x-mock-signature": signature, "content-type": "application/json"},
    )
    assert duplicate.status_code == 200
    assert duplicate.json()["duplicate"] is True


def test_agent_cannot_call_executor_write_tools_directly(client):
    run = run_agent(client, WEEKLY_MESSAGE)
    order_id = run["order_id"]
    # The agent only proposes. The executor token is never exposed to it, so a
    # direct write attempt through the public API is refused by RBAC/state.
    direct = client.post(f"/api/orders/{order_id}/approve", json={"expected_total": -1})
    assert direct.status_code == 409

