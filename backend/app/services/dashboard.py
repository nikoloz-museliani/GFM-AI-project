"""Dashboard aggregates computed from real backend rows. No hardcoded metrics."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    AgentRun,
    AuditLog,
    Basket,
    Family,
    Merchant,
    Order,
    OrderItem,
    OrderIssue,
    Product,
    Transaction,
    utcnow,
)
from .common import D, f, iso, money
from .family import budget_state, category_spend, month_start, recurring_with_products


def _month_key(dt) -> str:
    return dt.strftime("%Y-%m")


def monthly_history(db: Session, family_id: str, months: int = 6) -> list[dict[str, Any]]:
    now = utcnow()
    start = (now.replace(day=1) - timedelta(days=31 * (months - 1))).replace(day=1)
    rows = db.execute(
        select(Order.created_at, Order.total)
        .where(
            Order.family_id == family_id,
            Order.created_at >= start,
            Order.status.in_(("completed", "processing", "authorized", "unknown")),
        )
        .order_by(Order.created_at)
    ).all()
    buckets: dict[str, float] = {}
    for created_at, total in rows:
        key = _month_key(created_at)
        buckets[key] = buckets.get(key, 0.0) + float(total)
    out = []
    cursor = start
    for _ in range(months):
        key = _month_key(cursor)
        out.append({"month": key, "spent": round(buckets.get(key, 0.0), 2)})
        cursor = (cursor.replace(day=28) + timedelta(days=4)).replace(day=1)
    return out


def spend_by_merchant(db: Session, family_id: str) -> list[dict[str, Any]]:
    since = month_start()
    rows = db.execute(
        select(Merchant.name, func.coalesce(func.sum(OrderItem.line_total), 0))
        .join(OrderItem, OrderItem.merchant_id == Merchant.id)
        .join(Order, Order.id == OrderItem.order_id)
        .where(
            Order.family_id == family_id,
            Order.created_at >= since,
            Order.status.in_(("completed", "processing", "authorized", "unknown")),
        )
        .group_by(Merchant.name)
    ).all()
    return [{"merchant": name, "spent": float(value)} for name, value in rows]


def dashboard(db: Session, family_id: str) -> dict[str, Any]:
    family = db.get(Family, family_id)
    state = budget_state(db, family_id)
    now = utcnow()

    pending_orders = list(
        db.scalars(
            select(Order)
            .where(Order.family_id == family_id, Order.status.in_(("awaiting_approval", "processing", "unknown")))
            .order_by(Order.created_at.desc())
            .limit(6)
        )
    )
    recent_orders = list(
        db.scalars(select(Order).where(Order.family_id == family_id).order_by(Order.created_at.desc()).limit(6))
    )
    recent_runs = list(
        db.scalars(select(AgentRun).where(AgentRun.family_id == family_id).order_by(AgentRun.created_at.desc()).limit(5))
    )
    alerts = list(
        db.scalars(
            select(AuditLog)
            .where(AuditLog.family_id == family_id, AuditLog.result.in_(("block", "flag", "approval")))
            .order_by(AuditLog.seq.desc())
            .limit(6)
        )
    )
    issues = list(
        db.scalars(
            select(OrderIssue)
            .join(Order, Order.id == OrderIssue.order_id)
            .where(Order.family_id == family_id, OrderIssue.status.in_(("open", "dispute_prepared", "refund_processing")))
            .order_by(OrderIssue.detected_at.desc())
            .limit(5)
        )
    )

    # Recommendations are rule-based and derive from live data.
    recommendations = []
    recurring = recurring_with_products(db, family_id)
    due_soon = [r for r in recurring if r["due_in_days"] is not None and r["due_in_days"] <= 2]
    if due_soon:
        recommendations.append(
            {
                "kind": "restock",
                "title_ka": "მალე ამოიწურება",
                "body_ka": ", ".join(r["name_ka"] for r in due_soon[:4]) + " — შეფასება ისტორიიდან.",
                "action": "/assistant",
            }
        )
    if state["savings_month"] > 0:
        recommendations.append(
            {
                "kind": "savings",
                "title_ka": "დაზოგვა ამ თვეში",
                "body_ka": f"ოპტიმიზაციამ დაზოგა {f(state['savings_month']):.2f} ₾ შედარებით ყველაზე ძვირ ვარიანტთან.",
                "action": "/basket",
            }
        )
    if state["week_used_pct"] >= 80:
        recommendations.append(
            {
                "kind": "budget",
                "title_ka": "კვირეული ბიუჯეტის ზღვარი",
                "body_ka": f"კვირეული ბიუჯეტის {state['week_used_pct']}% გამოყენებულია.",
                "action": "/family",
            }
        )
    if state["pending_approvals"]:
        recommendations.append(
            {
                "kind": "approval",
                "title_ka": "ელოდება დამტკიცება",
                "body_ka": f"{state['pending_approvals']} შეკვეთა საჭიროებს ადამიანის გადაწყვეტილებას.",
                "action": "/assistant",
            }
        )

    return {
        "family": {
            "id": family.id,
            "name": family.name,
            "city": family.city,
            "members_count": family.members_count,
            "currency": family.currency,
        },
        "budget": state,
        "category_spend": category_spend(db, family_id),
        "monthly_history": monthly_history(db, family_id),
        "spend_by_merchant": spend_by_merchant(db, family_id),
        "pending_orders": [
            {
                "id": o.id,
                "status": o.status,
                "approval_status": o.approval_status,
                "total": money(o.total),
                "created_at": iso(o.created_at),
                "merchant_ids": o.merchant_ids or [],
                "approval_reasons": o.approval_reasons or [],
            }
            for o in pending_orders
        ],
        "recent_orders": [
            {
                "id": o.id,
                "status": o.status,
                "total": money(o.total),
                "created_at": iso(o.created_at),
                "merchant_ids": o.merchant_ids or [],
                "items_count": db.scalar(
                    select(func.count()).select_from(OrderItem).where(OrderItem.order_id == o.id)
                ),
            }
            for o in recent_orders
        ],
        "agent_runs": [
            {
                "id": r.id,
                "status": r.status,
                "planner": r.planner,
                "request_text": r.request_text,
                "created_at": iso(r.created_at),
                "order_id": r.order_id,
            }
            for r in recent_runs
        ],
        "security_alerts": [
            {
                "id": a.id,
                "seq": a.seq,
                "action": a.action,
                "rule": a.rule,
                "result": a.result,
                "message_ka": (a.detail or {}).get("message_ka") or a.action,
                "created_at": iso(a.created_at),
            }
            for a in alerts
        ],
        "issues": [
            {
                "id": i.id,
                "order_id": i.order_id,
                "kind": i.kind,
                "status": i.status,
                "confidence": i.confidence,
                "description_ka": i.description_ka,
                "detected_at": iso(i.detected_at),
            }
            for i in issues
        ],
        "recurring_due": recurring[:8],
        "recommendations": recommendations,
        "generated_at": iso(now),
        "data_note_ka": "ყველა მაჩვენებელი გამოითვლება ბაზაში არსებული შეკვეთებიდან. ფასები — დემო.",
    }
