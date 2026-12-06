from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    """Naive UTC, consistent across SQLite and PostgreSQL."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:14]}"


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


# --------------------------------------------------------------------------- #
# Identity / family
# --------------------------------------------------------------------------- #
class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("usr"))
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    # Demo-only bearer identity. There is no password auth in this MVP.
    api_token: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class Family(Base):
    __tablename__ = "families"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("fam"))
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    city: Mapped[str] = mapped_column(String(80), default="თბილისი")
    members_count: Mapped[int] = mapped_column(Integer, default=4)
    currency: Mapped[str] = mapped_column(String(3), default="GEL")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class FamilyMember(Base):
    __tablename__ = "family_members"
    __table_args__ = (UniqueConstraint("family_id", "user_id", name="uq_family_user"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("fm"))
    family_id: Mapped[str] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20), default="adult")  # owner | adult | child
    can_approve: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class FamilyPolicy(TimestampMixin, Base):
    __tablename__ = "family_policies"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("pol"))
    family_id: Mapped[str] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"), unique=True, index=True)
    monthly_budget: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("1500.00"))
    weekly_budget: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("250.00"))
    autonomous_limit: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("100.00"))
    currency: Mapped[str] = mapped_column(String(3), default="GEL")
    allowed_categories: Mapped[list] = mapped_column(JSON, default=list)
    category_limits: Mapped[dict] = mapped_column(JSON, default=dict)
    trust_merchant_ids: Mapped[list] = mapped_column(JSON, default=list)
    substitution_rules: Mapped[dict] = mapped_column(JSON, default=dict)
    approval_categories: Mapped[list] = mapped_column(JSON, default=list)
    mandate_expiry_days: Mapped[int] = mapped_column(Integer, default=7)
    auto_execute: Mapped[bool] = mapped_column(Boolean, default=True)


class FamilyPreference(TimestampMixin, Base):
    __tablename__ = "family_preferences"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("pref"))
    family_id: Mapped[str] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"), unique=True, index=True)
    preferred_brands: Mapped[dict] = mapped_column(JSON, default=dict)  # category -> [brand]
    sizes: Mapped[dict] = mapped_column(JSON, default=dict)
    exclusions: Mapped[list] = mapped_column(JSON, default=list)
    notes_ka: Mapped[str] = mapped_column(Text, default="")
    member_notes: Mapped[list] = mapped_column(JSON, default=list)  # non-medical preferences only


# --------------------------------------------------------------------------- #
# Merchants / catalog
# --------------------------------------------------------------------------- #
class Merchant(TimestampMixin, Base):
    __tablename__ = "merchants"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("mer"))
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    legal_name: Mapped[str] = mapped_column(String(200), default="")
    verification_status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|verified|rejected|suspended
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    tbc_partner: Mapped[bool] = mapped_column(Boolean, default=False)  # data field, NOT a trust shortcut
    available: Mapped[bool] = mapped_column(Boolean, default=True)
    city: Mapped[str] = mapped_column(String(80), default="თბილისი")
    categories: Mapped[list] = mapped_column(JSON, default=list)
    delivery_fee: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("5.00"))
    free_delivery_threshold: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("60.00"))
    delivery_eta_minutes: Mapped[int] = mapped_column(Integer, default=90)
    price_source: Mapped[str] = mapped_column(String(240), default="")
    price_source_date: Mapped[str] = mapped_column(String(20), default="")
    catalog_note_ka: Mapped[str] = mapped_column(Text, default="")


class Product(Base):
    __tablename__ = "products"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("prd"))
    name_ka: Mapped[str] = mapped_column(String(200), nullable=False)
    name_en: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    brand: Mapped[str] = mapped_column(String(80), default="")
    unit: Mapped[str] = mapped_column(String(20), default="ცალი")
    size_label: Mapped[str] = mapped_column(String(40), default="")
    is_otc: Mapped[bool] = mapped_column(Boolean, default=False)
    prescription_only: Mapped[bool] = mapped_column(Boolean, default=False)
    recurring_candidate: Mapped[bool] = mapped_column(Boolean, default=False)
    description: Mapped[str] = mapped_column(Text, default="")  # UNTRUSTED merchant content
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class MerchantProduct(TimestampMixin, Base):
    __tablename__ = "merchant_products"
    __table_args__ = (
        UniqueConstraint("merchant_id", "product_id", name="uq_merchant_product"),
        Index("ix_mp_merchant_category", "merchant_id"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("mp"))
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    sku: Mapped[str] = mapped_column(String(60), default="")
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    stock: Mapped[int] = mapped_column(Integer, default=0)
    price_source: Mapped[str] = mapped_column(String(240), default="")
    price_date: Mapped[str] = mapped_column(String(20), default="")


# --------------------------------------------------------------------------- #
# Memory
# --------------------------------------------------------------------------- #
class ShoppingHistory(Base):
    __tablename__ = "shopping_history"
    __table_args__ = (Index("ix_history_family_date", "family_id", "purchased_at"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("hist"))
    family_id: Mapped[str] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"), index=True)
    merchant_id: Mapped[str | None] = mapped_column(ForeignKey("merchants.id", ondelete="SET NULL"))
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0"))
    purchased_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    source: Mapped[str] = mapped_column(String(24), default="app")  # app | synthetic_bank
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)


class RecurringPurchase(TimestampMixin, Base):
    __tablename__ = "recurring_purchases"
    __table_args__ = (UniqueConstraint("family_id", "product_id", name="uq_family_recurring"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("rec"))
    family_id: Mapped[str] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    avg_interval_days: Mapped[float] = mapped_column(default=7.0)
    avg_quantity: Mapped[float] = mapped_column(default=1.0)
    last_purchased_at: Mapped[datetime | None] = mapped_column(DateTime)
    next_expected_at: Mapped[datetime | None] = mapped_column(DateTime)
    confidence: Mapped[float] = mapped_column(default=0.5)
    is_estimate: Mapped[bool] = mapped_column(Boolean, default=True)


# --------------------------------------------------------------------------- #
# Baskets / orders / payments
# --------------------------------------------------------------------------- #
class Basket(Base):
    __tablename__ = "baskets"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("bsk"))
    family_id: Mapped[str] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[str | None] = mapped_column(String(40), index=True)
    mode: Mapped[str] = mapped_column(String(24), default="multi_merchant")
    merchant_ids: Mapped[list] = mapped_column(JSON, default=list)
    items_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))
    delivery_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))
    baseline_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))
    savings: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))
    currency: Mapped[str] = mapped_column(String(3), default="GEL")
    status: Mapped[str] = mapped_column(String(24), default="proposed")
    notes_ka: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class BasketItem(Base):
    __tablename__ = "basket_items"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("bit"))
    basket_id: Mapped[str] = mapped_column(ForeignKey("baskets.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"))
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id", ondelete="CASCADE"))
    name_ka: Mapped[str] = mapped_column(String(200), default="")
    category: Mapped[str] = mapped_column(String(40), default="")
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0"))
    quoted_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0"))
    line_total: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0"))
    is_essential: Mapped[bool] = mapped_column(Boolean, default=True)
    preferred_brand: Mapped[bool] = mapped_column(Boolean, default=False)
    reason_ka: Mapped[str] = mapped_column(Text, default="")


class Order(TimestampMixin, Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_order_idempotency"),
        Index("ix_orders_family_status", "family_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("ord"))
    family_id: Mapped[str] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[str | None] = mapped_column(String(40), index=True)
    basket_id: Mapped[str | None] = mapped_column(ForeignKey("baskets.id", ondelete="SET NULL"))
    merchant_ids: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(28), default="draft")
    approval_status: Mapped[str] = mapped_column(String(24), default="not_required")
    approved_by: Mapped[str | None] = mapped_column(String(40))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    approval_note: Mapped[str] = mapped_column(Text, default="")
    items_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))
    delivery_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))
    currency: Mapped[str] = mapped_column(String(3), default="GEL")
    idempotency_key: Mapped[str] = mapped_column(String(80), nullable=False)
    mandate_id: Mapped[str | None] = mapped_column(String(40))
    recovery_count: Mapped[int] = mapped_column(Integer, default=0)
    failure_reason: Mapped[str] = mapped_column(Text, default="")
    approval_reasons: Mapped[list] = mapped_column(JSON, default=list)
    firewall_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    recovery_notes: Mapped[list] = mapped_column(JSON, default=list)
    explanation_ka: Mapped[str] = mapped_column(Text, default="")
    tracking_seeded: Mapped[bool] = mapped_column(Boolean, default=False)
    commission_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0"))  # demo field only
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("oit"))
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id"))
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id"))
    name_ka: Mapped[str] = mapped_column(String(200), default="")
    category: Mapped[str] = mapped_column(String(40), default="")
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0"))
    line_total: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0"))
    is_essential: Mapped[bool] = mapped_column(Boolean, default=True)


class PaymentMandate(Base):
    __tablename__ = "payment_mandates"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_mandate_idempotency"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("mnd"))
    user_id: Mapped[str] = mapped_column(String(40), nullable=False)
    family_id: Mapped[str] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"), index=True)
    order_id: Mapped[str | None] = mapped_column(String(40), index=True)
    merchant_ids: Mapped[list] = mapped_column(JSON, default=list)
    max_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))
    currency: Mapped[str] = mapped_column(String(3), default="GEL")
    allowed_categories: Mapped[list] = mapped_column(JSON, default=list)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    approval_status: Mapped[str] = mapped_column(String(20), default="pending")
    idempotency_key: Mapped[str] = mapped_column(String(80), nullable=False)
    note: Mapped[str] = mapped_column(Text, default="AP2-inspired local mandate; not official AP2 compliance.")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)


class Transaction(TimestampMixin, Base):
    __tablename__ = "transactions"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_txn_idempotency"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("txn"))
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    mandate_id: Mapped[str | None] = mapped_column(String(40))
    provider: Mapped[str] = mapped_column(String(12), default="mock")
    provider_ref: Mapped[str] = mapped_column(String(120), default="")
    status: Mapped[str] = mapped_column(String(20), default="created", index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))
    currency: Mapped[str] = mapped_column(String(3), default="GEL")
    result_code: Mapped[str] = mapped_column(String(80), default="")
    provider_status: Mapped[str] = mapped_column(String(80), default="")
    is_sandbox: Mapped[bool] = mapped_column(Boolean, default=True)
    idempotency_key: Mapped[str] = mapped_column(String(80), nullable=False)
    raw: Mapped[dict] = mapped_column(JSON, default=dict)


class WebhookEvent(Base):
    __tablename__ = "webhook_events"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)  # provider event id, dedupe key
    provider: Mapped[str] = mapped_column(String(12), default="mock")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    processed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class Refund(Base):
    __tablename__ = "refunds"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("rfd"))
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    transaction_id: Mapped[str | None] = mapped_column(String(40))
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))
    currency: Mapped[str] = mapped_column(String(3), default="GEL")
    status: Mapped[str] = mapped_column(String(24), default="proposed")
    reason: Mapped[str] = mapped_column(String(160), default="")
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    dispute_package: Mapped[dict] = mapped_column(JSON, default=dict)
    provider_ref: Mapped[str] = mapped_column(String(120), default="")
    is_sandbox: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)


class OrderIssue(Base):
    __tablename__ = "order_issues"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("iss"))
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(32), default="late_delivery")
    source: Mapped[str] = mapped_column(String(12), default="system")  # system | user
    status: Mapped[str] = mapped_column(String(24), default="open")
    confidence: Mapped[str] = mapped_column(String(20), default="verified")  # verified | user_claim
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    description_ka: Mapped[str] = mapped_column(Text, default="")
    detected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class TrackingEvent(Base):
    __tablename__ = "tracking_events"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("trk"))
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(40), default="")
    description_ka: Mapped[str] = mapped_column(Text, default="")
    verified: Mapped[bool] = mapped_column(Boolean, default=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


# --------------------------------------------------------------------------- #
# Audit / agent / demo / P1
# --------------------------------------------------------------------------- #
class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_family_created", "family_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("aud"))
    seq: Mapped[int] = mapped_column(Integer, default=0, index=True)
    family_id: Mapped[str | None] = mapped_column(String(40), index=True)
    actor: Mapped[str] = mapped_column(String(80), default="system")
    actor_type: Mapped[str] = mapped_column(String(20), default="system")  # agent | user | system | provider
    action: Mapped[str] = mapped_column(String(80), default="")
    rule: Mapped[str] = mapped_column(String(80), default="")
    result: Mapped[str] = mapped_column(String(16), default="info")  # allow | block | flag | info | error
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    prev_hash: Mapped[str] = mapped_column(String(64), default="")
    hash: Mapped[str] = mapped_column(String(64), default="", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class AgentRun(Base):
    __tablename__ = "agent_runs"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("run"))
    family_id: Mapped[str] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(String(40), default="")
    request_text: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(24), default="running")
    planner: Mapped[str] = mapped_column(String(40), default="deterministic-fallback")
    llm_model: Mapped[str] = mapped_column(String(120), default="")
    steps: Mapped[list] = mapped_column(JSON, default=list)
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    basket_id: Mapped[str | None] = mapped_column(String(40))
    order_id: Mapped[str | None] = mapped_column(String(40))
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)


class DemoFlag(TimestampMixin, Base):
    __tablename__ = "demo_flags"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    description_ka: Mapped[str] = mapped_column(Text, default="")
    target: Mapped[str] = mapped_column(String(80), default="")


class MoneyRequest(Base):
    __tablename__ = "money_requests"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("mreq"))
    family_id: Mapped[str] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"), index=True)
    from_member_id: Mapped[str] = mapped_column(String(40), default="")
    to_member_id: Mapped[str] = mapped_column(String(40), default="")
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))
    currency: Mapped[str] = mapped_column(String(3), default="GEL")
    reason: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="requested")
    transfer_instructions: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("ntf"))
    family_id: Mapped[str] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"), index=True)
    channel: Mapped[str] = mapped_column(String(20), default="in_app")
    kind: Mapped[str] = mapped_column(String(30), default="info")
    title: Mapped[str] = mapped_column(String(200), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class AutoShoppingRule(Base):
    __tablename__ = "auto_shopping_rules"
    __table_args__ = (UniqueConstraint("family_id", "product_id"),)
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("auto"))
    family_id: Mapped[str] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id"))
    owner_id: Mapped[str] = mapped_column(String(40))
    quantity: Mapped[int] = mapped_column(Integer)
    interval_days: Mapped[int] = mapped_column(Integer)
    max_total: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_attempt: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
