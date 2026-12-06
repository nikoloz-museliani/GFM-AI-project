from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select

from app.db import SessionLocal
from app.merchants.catalog import calculate_delivery
from app.models import Merchant, MerchantProduct, Product
from app.security import firewall


def _line(db, merchant_id: str, product_id: str, quantity: int = 1) -> dict:
    product = db.get(Product, product_id)
    link = db.scalar(
        select(MerchantProduct).where(
            MerchantProduct.merchant_id == merchant_id, MerchantProduct.product_id == product_id
        )
    )
    assert product and link, f"seed row missing for {merchant_id}/{product_id}"
    price = Decimal(link.price)
    return {
        "product_id": product_id,
        "merchant_id": merchant_id,
        "name_ka": product.name_ka,
        "category": product.category,
        "quantity": quantity,
        "unit_price": price,
        "quoted_price": price,
        "line_total": price * quantity,
    }


def _totals(db, items) -> tuple[Decimal, Decimal, Decimal]:
    items_total = sum((i["line_total"] for i in items), Decimal("0"))
    delivery_total = Decimal("0")
    for mid in {i["merchant_id"] for i in items}:
        subtotal = sum((i["line_total"] for i in items if i["merchant_id"] == mid), Decimal("0"))
        calc = calculate_delivery(db, mid, subtotal)
        if calc.get("ok"):
            delivery_total += Decimal(str(calc["delivery_fee"]))
    return items_total, delivery_total, items_total + delivery_total


def _evaluate(db, items, **overrides):
    items_total, delivery_total, total = _totals(db, items)
    payload = dict(
        family_id="fam_demo",
        user_id="usr_nino",
        items=items,
        merchant_ids=sorted({i["merchant_id"] for i in items}),
        items_total=items_total,
        delivery_total=delivery_total,
        total=total,
        idempotency_key=f"test:{id(items)}",
        actor_type="commerce_executor",
        actor="commerce_executor",
    )
    payload.update(overrides)
    return firewall.evaluate(db, commit_audit=False, **payload)


def test_agent_can_never_initiate_payment(client):
    db = SessionLocal()
    try:
        items = [_line(db, "mer_market24", "prd_001"), _line(db, "mer_market24", "prd_002")]
        result = _evaluate(db, items, actor_type="agent", actor="agent")
        assert result["allowed"] is False
        assert any(b["rule"] == "agent_authority" for b in result["blocks"])
    finally:
        db.close()


def test_unverified_merchant_is_blocked(client):
    db = SessionLocal()
    try:
        db.get(Merchant, "mer_unverified").verification_status = "pending"
        db.flush()
        items = [_line(db, "mer_unverified", "prd_001")]
        result = _evaluate(db, items)
        assert result["allowed"] is False
        assert any(b["rule"] == "merchant_verified" for b in result["blocks"])
    finally:
        db.close()


def test_prescription_pharmacy_is_blocked(client):
    db = SessionLocal()
    try:
        items = [_line(db, "mer_pharmacy", "prd_098")]
        result = _evaluate(db, items)
        assert result["allowed"] is False
        assert any(b["rule"] == "pharmacy_prescription" for b in result["blocks"])
    finally:
        db.close()


def test_quantity_above_maximum_is_blocked(client):
    db = SessionLocal()
    try:
        items = [_line(db, "mer_market24", "prd_001", quantity=11)]
        result = _evaluate(db, items)
        assert result["allowed"] is False
        assert any(b["rule"] == "tool_input_validation" for b in result["blocks"])
    finally:
        db.close()


def test_price_drift_since_proposal_is_blocked(client):
    db = SessionLocal()
    try:
        items = [_line(db, "mer_market24", "prd_001")]
        items[0]["quoted_price"] = Decimal(items[0]["quoted_price"]) - Decimal("1.00")
        result = _evaluate(db, items)
        assert result["allowed"] is False
        assert any(b["rule"] == "price_change" for b in result["blocks"])
    finally:
        db.close()


def test_line_total_tampering_is_blocked(client):
    db = SessionLocal()
    try:
        items = [_line(db, "mer_market24", "prd_001")]
        items[0]["line_total"] = Decimal("0.01")
        result = _evaluate(db, items)
        assert result["allowed"] is False
        assert any(b["rule"] == "tool_input_validation" for b in result["blocks"])
    finally:
        db.close()


def test_amount_above_autonomous_limit_requires_approval(client):
    db = SessionLocal()
    try:
        items = [
            _line(db, "mer_market24", "prd_001", quantity=10),
            _line(db, "mer_market24", "prd_002", quantity=10),
            _line(db, "mer_market24", "prd_003", quantity=10),
        ]
        result = _evaluate(db, items)
        assert result["allowed"] is True
        assert result["requires_approval"] is True
        assert any(a["rule"] == "autonomous_limit" for a in result["approvals"])
    finally:
        db.close()


def test_merchant_available_flag_is_respected(client):
    db = SessionLocal()
    try:
        night = db.get(Merchant, "mer_night")
        night.available = False
        db.flush()
        items = [_line(db, "mer_night", "prd_001")]
        result = _evaluate(db, items)
        assert result["allowed"] is False
        assert any(b["rule"] == "merchant_available" for b in result["blocks"])
    finally:
        db.rollback()
        db.close()
