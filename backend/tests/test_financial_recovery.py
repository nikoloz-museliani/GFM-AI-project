from decimal import Decimal

from app.services.financial_recovery import recovery_options


def analyze(cost, cash, week=250, month=1500):
    return recovery_options(Decimal(str(cost)), Decimal(str(cash)),
                            {"week_remaining": week, "month_remaining": month})


def test_cash_shortfall():
    r = analyze(120, 80)
    assert r["cash_gap"] == 40
    assert r["policy_gap"] == 0
    assert r["illustrative_schedule"] == [30, 30, 30, 30]
    assert r["financing_activated"] is False
    assert r["real_bank_connection"] is False


def test_policy_cannot_be_bypassed():
    r = analyze(120, 80, week=60)
    assert r["available"] == 60
    assert r["policy_gap"] == 60
    assert r["illustrative_schedule"] == []
    assert "family" not in [o["id"] for o in r["options"]]


def test_zero_cash_and_sufficient_cash():
    assert analyze(120, 0)["illustrative_schedule"] == []
    assert analyze(120, 150)["options"] == []
    assert analyze(120, 150)["shortfall"] == 0


def test_schedule_rounding():
    r = analyze(100.01, 80)
    assert sum(Decimal(str(x)) for x in r["illustrative_schedule"]) == Decimal("100.01")
