from __future__ import annotations

from tests.helpers import WEEKLY_MESSAGE, run_agent


def test_health_and_meta(client):
    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["ok"] is True
    assert body["sandbox"] is True


def test_bootstrap_is_real_data(client):
    data = client.get("/api/bootstrap").json()
    assert data["family"]["id"] == "fam_demo"
    assert data["family"]["members_count"] == 4
    assert data["budget"]["monthly_budget"] == 1500.0
    assert data["budget"]["weekly_budget"] == 250.0
    assert data["budget"]["autonomous_limit"] == 100.0
    assert data["identity"]["can_approve"] is True
    assert len(data["merchants"]) >= 3
    assert data["llm"]["configured"] is False
    assert data["llm"]["planner_fallback"]


def test_dashboard_uses_live_aggregates(client):
    data = client.get("/api/dashboard").json()
    assert data["family"]["members_count"] == 4
    assert "monthly_history" in data
    assert "data_note_ka" in data
    # After a reset there are no completed orders from this test session yet.
    assert data["budget"]["month_spent"] >= 0


def test_family_memory_has_history_and_estimates(client):
    data = client.get("/api/family/memory").json()
    assert len(data["members"]) == 4
    assert data["recurring"], "estimated recurring items expected"
    assert all(item["is_estimate"] for item in data["recurring"])
    assert data["category_frequency"]
    assert "privacy_note_ka" in data


def test_agent_run_requires_human_approval_over_limit(client):
    run = run_agent(client, WEEKLY_MESSAGE)
    assert run["status"] == "awaiting_approval"
    assert run["planner"] == "deterministic-fallback"
    assert run["basket"]["total"] > 100  # above autonomous limit
    assert run["order"]["approval_status"] == "pending"
    keys = [step["key"] for step in run["steps"]]
    assert "security_check" in keys
    security = next(s for s in run["steps"] if s["key"] == "security_check")
    assert security["data"]["checks"], "firewall checks must be persisted in the timeline"
    assert any(c["rule"] == "autonomous_limit" and c["status"] == "approval" for c in security["data"]["checks"])

