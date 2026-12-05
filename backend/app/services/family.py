"""Family context, budget arithmetic and safe serializers."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    Basket,
    Family,
    FamilyMember,
    FamilyPolicy,
    FamilyPreference,
    Order,
    OrderItem,
    Product,
    RecurringPurchase,
    User,
    utcnow,
)
from .common import D, money

SPENT_STATUSES = ("authorized", "processing", "completed", "refunded")
PENDING_STATUSES = ("draft", "awaiting_approval")
RESERVED_STATUSES = ("unknown",)


def get_family(db: Session, family_id: str) -> Family:
    family = db.get(Family, family_id)
    if not family:
        raise ValueError("family_not_found")
    return family


def get_policy(db: Session, family_id: str) -> FamilyPolicy:
    policy = db.scalar(select(FamilyPolicy).where(FamilyPolicy.family_id == family_id))
    if not policy:
        raise ValueError("policy_not_found")
    return policy


def get_preferences(db: Session, family_id: str) -> FamilyPreference:
    pref = db.scalar(select(FamilyPreference).where(FamilyPreference.family_id == family_id))
    if not pref:
        pref = FamilyPreference(family_id=family_id)
        db.add(pref)
        db.flush()
    return pref


def members(db: Session, family_id: str) -> list[dict[str, Any]]:
    rows = db.execute(
        select(FamilyMember, User)
        .join(User, User.id == FamilyMember.user_id)
        .where(FamilyMember.family_id == family_id)
        .order_by(FamilyMember.created_at)
    ).all()
    return [
        {
            "id": m.id,
            "user_id": u.id,
            "name": u.full_name,
            "email": u.email,
            "role": m.role,
            "can_approve": m.can_approve,
        }
        for m, u in rows
    ]


def month_start(now=None):
    now = now or utcnow()
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def week_start(now=None):
    now = now or utcnow()
    return now - timedelta(days=7)


def _orders_sum(db: Session, family_id: str, since, statuses: tuple[str, ...]) -> Decimal:
    value = db.scalar(
        select(func.coalesce(func.sum(Order.total), 0)).where(
            Order.family_id == family_id,
            Order.created_at >= since,
            Order.status.in_(statuses),
        )
    )
    return money(value)


def budget_state(db: Session, family_id: str) -> dict[str, Any]:
    policy = get_policy(db, family_id)
    now = utcnow()
    m_start, w_start = month_start(now), week_start(now)

    committed_month = _orders_sum(db, family_id, m_start, SPENT_STATUSES + RESERVED_STATUSES)
    spent_month = _orders_sum(db, family_id, m_start, ("completed", "processing", "authorized"))
    unknown_month = _orders_sum(db, family_id, m_start, RESERVED_STATUSES)
    spent_week = _orders_sum(db, family_id, w_start, SPENT_STATUSES + RESERVED_STATUSES)

    pending_rows = list(
        db.scalars(
            select(Order)
            .where(Order.family_id == family_id, Order.status == "awaiting_approval")
            .order_by(Order.created_at.desc())
        )
    )
    savings = db.scalar(
        select(func.coalesce(func.sum(Basket.savings), 0))
        .join(Order, Order.basket_id == Basket.id)
        .where(
            Order.family_id == family_id,
            Order.created_at >= m_start,
            Order.status.in_(("completed", "processing", "authorized")),
        )
    )

    monthly_budget = money(policy.monthly_budget)
    weekly_budget = money(policy.weekly_budget)
    remaining = money(monthly_budget - committed_month)
    weekly_remaining = money(weekly_budget - spent_week)

    return {
        "monthly_budget": monthly_budget,
        "weekly_budget": weekly_budget,
        "autonomous_limit": money(policy.autonomous_limit),
        "currency": policy.currency,
        "month_spent": spent_month,
        "month_committed": committed_month,
        "month_reserved_unknown": unknown_month,
        "week_spent": spent_week,
        "month_remaining": remaining,
        "week_remaining": weekly_remaining,
        "month_used_pct": round(float(committed_month / monthly_budget * 100), 1) if monthly_budget else 0.0,
        "week_used_pct": round(float(spent_week / weekly_budget * 100), 1) if weekly_budget else 0.0,
        "savings_month": money(savings),
        "pending_approvals": len(pending_rows),
        "pending_approval_ids": [o.id for o in pending_rows],
        "period": {
            "month_start": m_start.isoformat(),
            "week_start": w_start.isoformat(),
        },
    }


def category_spend(db: Session, family_id: str, since=None) -> dict[str, float]:
    since = since or month_start()
    rows = db.execute(
        select(Product.category, func.coalesce(func.sum(OrderItem.line_total), 0))
        .join(OrderItem, OrderItem.product_id == Product.id)
        .join(Order, Order.id == OrderItem.order_id)
        .where(
            Order.family_id == family_id,
            Order.created_at >= since,
            Order.status.in_(("completed", "processing", "authorized", "unknown")),
        )
        .group_by(Product.category)
    ).all()
    return {category: float(value) for category, value in rows}


def recurring_with_products(db: Session, family_id: str) -> list[dict[str, Any]]:
    rows = db.execute(
        select(RecurringPurchase, Product)
        .join(Product, Product.id == RecurringPurchase.product_id)
        .where(RecurringPurchase.family_id == family_id)
        .order_by(RecurringPurchase.next_expected_at)
    ).all()
    now = utcnow()
    out = []
    for rec, product in rows:
        due_in = round((rec.next_expected_at - now).total_seconds() / 86400, 1) if rec.next_expected_at else None
        out.append(
            {
                "product_id": product.id,
                "name_ka": product.name_ka,
                "name_en": product.name_en,
                "category": product.category,
                "brand": product.brand,
                "size_label": product.size_label,
                "interval_days": rec.avg_interval_days,
                "avg_quantity": rec.avg_quantity,
                "last_purchased_at": rec.last_purchased_at.isoformat() + "Z" if rec.last_purchased_at else None,
                "next_expected_at": rec.next_expected_at.isoformat() + "Z" if rec.next_expected_at else None,
                "due_in_days": due_in,
                "confidence": rec.confidence,
                "is_estimate": True,
                "estimate_note_ka": "შეფასება ისტორიიდან — ოჯახის რეალური მარაგი უცნობია.",
            }
        )
    return out


def policy_payload(db: Session, family_id: str) -> dict[str, Any]:
    policy = get_policy(db, family_id)
    pref = get_preferences(db, family_id)
    return {
        "policy": {
            "monthly_budget": money(policy.monthly_budget),
            "weekly_budget": money(policy.weekly_budget),
            "autonomous_limit": money(policy.autonomous_limit),
            "currency": policy.currency,
            "allowed_categories": policy.allowed_categories or [],
            "category_limits": policy.category_limits or {},
            "trusted_merchant_ids": policy.trust_merchant_ids or [],
            "substitution_rules": policy.substitution_rules or {},
            "approval_categories": policy.approval_categories or [],
            "mandate_expiry_days": policy.mandate_expiry_days,
            "auto_execute": policy.auto_execute,
            "updated_at": policy.updated_at.isoformat() + "Z",
        },
        "preferences": {
            "preferred_brands": pref.preferred_brands or {},
            "sizes": pref.sizes or {},
            "exclusions": pref.exclusions or [],
            "notes_ka": pref.notes_ka,
            "member_notes": pref.member_notes or [],
        },
        "members": members(db, family_id),
    }


def update_policy(db: Session, family_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    policy = get_policy(db, family_id)
    pref = get_preferences(db, family_id)
    allowed = {
        "monthly_budget",
        "weekly_budget",
        "autonomous_limit",
        "allowed_categories",
        "category_limits",
        "trusted_merchant_ids",
        "substitution_rules",
        "approval_categories",
        "mandate_expiry_days",
        "auto_execute",
    }
    for key, value in (payload.get("policy") or {}).items():
        if key not in allowed:
            continue
        if key in ("monthly_budget", "weekly_budget", "autonomous_limit"):
            value = D(value)
        setattr(policy, key, value)
    prefs = payload.get("preferences") or {}
    for key in ("preferred_brands", "sizes", "exclusions", "notes_ka", "member_notes"):
        if key in prefs:
            setattr(pref, key, prefs[key])
    db.commit()
    return policy_payload(db, family_id)


def serialize_order_brief(order: Order) -> dict[str, Any]:
    return {
        "id": order.id,
        "status": order.status,
        "approval_status": order.approval_status,
        "total": money(order.total),
        "currency": order.currency,
        "merchant_ids": order.merchant_ids or [],
        "created_at": order.created_at.isoformat() + "Z",
    }
