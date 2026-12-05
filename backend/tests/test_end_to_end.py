from __future__ import annotations

from tests.helpers import WEEKLY_MESSAGE, approve, run_agent


def test_full_purchase_then_postpurchase_refund(client):
    run = run_agent(client, WEEKLY_MESSAGE)
    order_id = run["order_id"]
    assert run["basket"]["total"] > 0

    approved = approve(client, run)
    assert approved["execution"]["ok"] is True
    assert approved["execution"]["status"] == "completed"
    assert approved["order"]["status"] == "completed"

    # A second payment attempt must be blocked by the duplicate-transaction guard.
    again = client.post(f"/api/orders/{order_id}/pay", json={"provider": "mock"})
    assert again.status_code == 200
    assert again.json()["execution"]["duplicate"] is True
    assert len(again.json()["order"]["transactions"]) == 1

    # Post-purchase monitoring: missing item -> verified evidence -> sandbox refund.
    simulated = client.post(f"/api/orders/{order_id}/simulate-delivery?scenario=missing")
    assert simulated.status_code == 200
    kinds = {issue["kind"] for issue in simulated.json()["detected_issues"]}
    assert "missing_item" in kinds

    order = client.get(f"/api/orders/{order_id}").json()
    issue = next(i for i in order["issues"] if i["kind"] == "missing_item")
    assert issue["confidence"] == "verified"
    assert issue["status"] in ("refund_confirmed", "refund_processing")
    assert order["tracking"], "tracking timeline must exist"
    refunds = order["refunds"]
    assert refunds, "a sandbox refund must be created for verified missing item"
    assert refunds[0]["is_sandbox"] is True
    assert refunds[0]["status"] == "confirmed"


def test_manual_user_issue_is_not_auto_verified(client):
    run = run_agent(client, WEEKLY_MESSAGE)
    order_id = run["order_id"]
    approve(client, run)

    response = client.post(
        f"/api/orders/{order_id}/report-issue",
        json={"kind": "damaged_item", "description": "ყუთი დაზიანებული იყო", "evidence": {}},
    )
    assert response.status_code == 200, response.text
    order = client.get(f"/api/orders/{order_id}").json()
    issue = next(i for i in order["issues"] if i["kind"] == "damaged_item")
    assert issue["confidence"] == "user_claim"
    assert issue["status"] in ("open", "dispute_prepared")
    assert all(r["status"] != "confirmed" and r["amount"] == 0 for r in order["refunds"]), (
        "user claim without evidence must not trigger a confirmed refund"
    )


def test_reject_order_prevents_payment(client):
    run = run_agent(client, WEEKLY_MESSAGE)
    order_id = run["order_id"]
    response = client.post(f"/api/orders/{order_id}/reject", json={"note": "ძვირია"})
    assert response.status_code == 200
    assert response.json()["order"]["status"] == "cancelled"
    pay = client.post(f"/api/orders/{order_id}/pay", json={"provider": "mock"})
    assert pay.status_code in (200, 409)
    order = client.get(f"/api/orders/{order_id}").json()
    assert order["transactions"] == []


def test_non_approver_cannot_approve(client, as_user):
    run = run_agent(client, WEEKLY_MESSAGE)
    order_id = run["order_id"]
    teen = as_user("usr_mariam")
    denied = teen.post(
        f"/api/orders/{order_id}/approve",
        json={"expected_total": run["basket"]["total"], "basket_id": run["basket"]["id"]},
    )
    assert denied.status_code == 409
    assert denied.json()["detail"]["code"] == "not_authorized"
    as_user("usr_nino")


def test_other_family_cannot_read_order(client, as_user):
    run = run_agent(client, WEEKLY_MESSAGE)
    order_id = run["order_id"]
    outsider = as_user("usr_other")
    assert outsider.get(f"/api/orders/{order_id}").status_code == 404
    assert outsider.get(f"/api/orders/{order_id}/refund").status_code in (404, 405)
    assert outsider.get("/api/security/audit").status_code == 200  # only own family's log
    entries = outsider.get("/api/security/audit").json()
    assert all(e["family_id"] in (None, "fam_other") for e in entries)
    as_user("usr_nino")


def test_stale_expected_total_is_refused(client):
    run = run_agent(client, WEEKLY_MESSAGE)
    response = client.post(
        f"/api/orders/{run['order_id']}/approve",
        json={"expected_total": run["basket"]["total"] - 1, "basket_id": run["basket"]["id"]},
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "basket_changed"

