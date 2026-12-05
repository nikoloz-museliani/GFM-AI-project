"""Post-purchase monitoring, sandbox refunds and dispute packages.

Distinguishes SYSTEM-VERIFIED evidence (tracking events) from USER CLAIMS.
A refund is never marked complete until the provider adapter confirms it.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    Merchant,
    Order,
    OrderIssue,
    OrderItem,
    Refund,
    TrackingEvent,
    Transaction,
    utcnow,
)
from ..payments.base import ProviderNotConfigured
from ..payments.registry import get_provider
from ..services import audit, demo
from ..services.common import D, f, iso, money
from ..services.family import get_policy
from ..services.orders import refunds_payload

USER_REPORT_KINDS = {"missing_item", "damaged_item", "wrong_item", "late_delivery", "other"}
KIND_LABELS_KA = {
    "late_delivery": "მიტანის დაგვიანება",
    "missing_item": "აკლია პროდუქტი",
    "damaged_item": "დაზიანებული პროდუქტი",
    "wrong_item": "არასწორი პროდუქტი",
    "status_mismatch": "სტატუსის შეუსაბამობა",
    "other": "სხვა პრობლემა",
}


def _merchant_eta(db: Session, order: Order) -> int:
    etas = [
        m.delivery_eta_minutes
        for m in db.scalars(select(Merchant).where(Merchant.id.in_(order.merchant_ids or []))).all()
    ]
    return max(etas) if etas else 120


def _add_event(db: Session, order: Order, code: str, text: str, occurred_at=None, verified=True) -> TrackingEvent:
    event = TrackingEvent(
        order_id=order.id,
        code=code,
        description_ka=text,
        verified=verified,
        occurred_at=occurred_at or utcnow(),
    )
    db.add(event)
    return event


def simulate_delivery(db: Session, order: Order, scenario: str = "normal") -> dict[str, Any]:
    """Sandbox-only delivery simulation. Advances the order clock so that
    detection can run immediately in the demo."""
    if order.status not in ("completed", "refunded"):
        return {"ok": False, "error": "order_not_completed", "message_ka": "სიმულაცია მხოლოდ დასრულებულ შეკვეთაზეა შესაძლებელი."}
    eta = _merchant_eta(db, order)
    now = utcnow()
    existing = db.scalar(select(TrackingEvent).where(TrackingEvent.order_id == order.id))
    if existing:
        # Reset simulation events so scenarios are repeatable.
        for event in db.scalars(select(TrackingEvent).where(TrackingEvent.order_id == order.id)):
            db.delete(event)
        db.flush()

    if scenario == "late":
        order.completed_at = now - timedelta(minutes=eta + 8 * 60)
    elif scenario == "missing":
        order.completed_at = now - timedelta(minutes=eta + 60)
    else:
        order.completed_at = now - timedelta(minutes=eta + 5)

    base = order.completed_at
    _add_event(db, order, "order_confirmed", "შეკვეთა დადასტურებულია მაღაზიაში.", base)
    _add_event(db, order, "payment_verified", "გადახდა დადასტურებულია პროვაიდერის მიერ (სანდბოქსი).", base)
    _add_event(db, order, "packed", "შეკვეთა შეფუთულია.", base + timedelta(minutes=20))
    _add_event(db, order, "out_for_delivery", "კურიერი გზაშია.", base + timedelta(minutes=45))

    if scenario == "late":
        _add_event(
            db,
            order,
            "delivery_delayed",
            f"მიტანა დაგვიანებულია — მოსალოდნელი იყო {eta} წუთში, ჯერ არ მოწოდებულა.",
            now,
        )
    else:
        _add_event(db, order, "delivered", "შეკვეთა მიწოდებულია.", base + timedelta(minutes=eta))
        if scenario == "missing":
            _add_event(db, order, "package_incomplete", "მიწოდებული შეკვეთა არასრულია (დემო სიგნალი).", now)

    order.tracking_seeded = True
    db.flush()
    audit.log(
        db,
        family_id=order.family_id,
        actor="demo_harness",
        actor_type="system",
        action="delivery_simulated",
        rule="sandbox_tracking",
        result="info",
        detail={"order_id": order.id, "scenario": scenario, "sandbox": True},
    )
    detected = detect_issues(db, order)
    db.commit()
    return {"ok": True, "scenario": scenario, "detected_issues": detected, "sandbox": True, "order": order_payload_light(db, order)}


def detect_issues(db: Session, order: Order) -> list[dict[str, Any]]:
    if order.status not in ("completed", "refunded"):
        return []
    eta = _merchant_eta(db, order)
    events = list(
        db.scalars(select(TrackingEvent).where(TrackingEvent.order_id == order.id).order_by(TrackingEvent.occurred_at))
    )
    if not events:
        return []
    codes = {e.code for e in events}
    completed_at = order.completed_at or order.created_at
    expected = completed_at + timedelta(minutes=eta)
    now = utcnow()
    flags = demo.all_flags(db)

    existing = {i.kind for i in db.scalars(select(OrderIssue).where(OrderIssue.order_id == order.id))}
    created: list[dict[str, Any]] = []

    is_late = "delivered" not in codes and (now > expected + timedelta(minutes=30) or "delivery_delayed" in codes)
    if is_late and "late_delivery" not in existing:
        issue = OrderIssue(
            order_id=order.id,
            kind="late_delivery",
            source="system",
            confidence="verified",
            evidence={
                "eta_minutes": eta,
                "expected_delivery": expected.isoformat(),
                "checked_at": now.isoformat(),
                "tracking_codes": sorted(codes),
                "source": "sandbox tracking events",
            },
            description_ka="სისტემამ დააფიქსირა მიტანის დაგვიანება ტრეკინგის მოვლენებიდან.",
        )
        db.add(issue)
        created.append({"kind": "late_delivery", "confidence": "verified"})
        existing.add("late_delivery")

    if "package_incomplete" in codes and "missing_item" not in existing:
        items = list(db.scalars(select(OrderItem).where(OrderItem.order_id == order.id)))
        issue = OrderIssue(
            order_id=order.id,
            kind="missing_item",
            source="system",
            confidence="verified",
            evidence={
                "tracking_codes": sorted(codes),
                "candidate_item": items[0].name_ka if items else None,
                "source": "sandbox tracking event package_incomplete",
            },
            description_ka="ტრეკინგის მოვლენა მიუთითებს, რომ მიწოდებული შეკვეთა არასრულია.",
        )
        db.add(issue)
        created.append({"kind": "missing_item", "confidence": "verified"})
        existing.add("missing_item")

    if flags.get("late_delivery") and "late_delivery" not in existing:
        issue = OrderIssue(
            order_id=order.id,
            kind="late_delivery",
            source="system",
            confidence="verified",
            evidence={"source": "demo flag", "eta_minutes": eta},
            description_ka="დემო სცენარი: დაფიქსირდა მიტანის დაგვიანება.",
        )
        db.add(issue)
        created.append({"kind": "late_delivery", "confidence": "verified"})
        existing.add("late_delivery")

    if flags.get("missing_item") and "missing_item" not in existing:
        items = list(db.scalars(select(OrderItem).where(OrderItem.order_id == order.id)))
        issue = OrderIssue(
            order_id=order.id,
            kind="missing_item",
            source="system",
            confidence="verified",
            evidence={"source": "demo flag", "candidate_item": items[0].name_ka if items else None},
            description_ka="დემო სცენარი: მიწოდებულ შეკვეთას აკლია პროდუქტი.",
        )
        db.add(issue)
        created.append({"kind": "missing_item", "confidence": "verified"})
        existing.add("missing_item")

    db.flush()
    if created:
        audit.log(
            db,
            family_id=order.family_id,
            actor="post_purchase_monitor",
            actor_type="system",
            action="issue_detected",
            rule="post_purchase",
            result="flag",
            detail={"order_id": order.id, "issues": created},
        )
        db.commit()
        for issue in db.scalars(select(OrderIssue).where(OrderIssue.order_id == order.id, OrderIssue.status == "open")):
            resolve_issue(db, order, issue)
    return created


def _timeline(db: Session, order: Order) -> list[dict[str, Any]]:
    events = db.scalars(select(TrackingEvent).where(TrackingEvent.order_id == order.id).order_by(TrackingEvent.occurred_at))
    return [
        {
            "code": e.code,
            "description_ka": e.description_ka,
            "occurred_at": iso(e.occurred_at),
            "verified": e.verified,
        }
        for e in events
    ]


def dispute_package(db: Session, order: Order, issue: OrderIssue) -> dict[str, Any]:
    items = list(db.scalars(select(OrderItem).where(OrderItem.order_id == order.id)))
    merchants = list(db.scalars(select(Merchant).where(Merchant.id.in_(order.merchant_ids or []))))
    package = {
        "sandbox": True,
        "disclaimer_ka": "ეს არის მომზადებული სადავო პაკეტი — რეალური დავა არ არის გაგზავნილი.",
        "issue": issue.kind,
        "issue_label_ka": KIND_LABELS_KA.get(issue.kind, issue.kind),
        "confidence": issue.confidence,
        "order": {
            "id": order.id,
            "total": f(order.total),
            "currency": order.currency,
            "merchants": [m.name for m in merchants],
            "items": [
                {"name": i.name_ka, "quantity": i.quantity, "line_total": f(i.line_total)} for i in items
            ],
            "paid_at": iso(order.completed_at),
        },
        "timeline": _timeline(db, order),
        "evidence": issue.evidence or {},
        "evidence_quality_ka": (
            "სისტემურად დადასტურებული ტრეკინგის მონაცემები"
            if issue.confidence == "verified"
            else "მომხმარებლის განაცხადი — დამატებითი მტკიცებულება საჭიროა"
        ),
        "message_draft_ka": (
            f"გამარჯობა, შეკვეთა {order.id}-თან დაკავშირებით აღმოჩნდა პრობლემა: "
            f"{KIND_LABELS_KA.get(issue.kind, issue.kind)}. გთხოვთ, გადახედოთ ტრეკინგის ისტორიას და "
            "დაადასტუროთ კომპენსაცია ან შეცვლა. ტრანზაქციის დეტალები დართულია."
        ),
        "requested_resolution_ka": "სანდბოქსის ნაწილობრივი ან სრული დაბრუნება / შეცვლა — ადამიანის განხილვით.",
        "created_at": utcnow().isoformat(),
    }
    return package


def resolve_issue(db: Session, order: Order, issue: OrderIssue) -> dict[str, Any]:
    policy = get_policy(db, order.family_id)
    autonomous = D(policy.autonomous_limit)
    items = list(db.scalars(select(OrderItem).where(OrderItem.order_id == order.id)))
    amount = D("0")
    reason = ""

    if issue.kind == "late_delivery":
        amount = D(order.delivery_total)
        reason = "მიტანის დაგვიანების კომპენსაცია (მიწოდების საფასური)"
    elif issue.kind == "missing_item":
        target_name = (issue.evidence or {}).get("candidate_item")
        item = next((i for i in items if i.name_ka == target_name), items[0] if items else None)
        amount = D(item.line_total) if item else D("0")
        reason = f"დაკარგული პროდუქტის კომპენსაცია: {item.name_ka if item else '—'}"
    else:
        amount = D("0")

    evidence_verified = issue.confidence == "verified"
    can_auto = evidence_verified and amount > 0 and amount <= autonomous

    if not can_auto:
        package = dispute_package(db, order, issue)
        refund = Refund(
            order_id=order.id,
            amount=amount,
            currency=order.currency,
            status="dispute_prepared",
            reason=reason or KIND_LABELS_KA.get(issue.kind, issue.kind),
            evidence={"issue_id": issue.id, "confidence": issue.confidence, "evidence": issue.evidence or {}},
            dispute_package=package,
            is_sandbox=True,
        )
        db.add(refund)
        issue.status = "dispute_prepared"
        db.flush()
        audit.log(
            db,
            family_id=order.family_id,
            actor="post_purchase_monitor",
            actor_type="system",
            action="dispute_package_prepared",
            rule="post_purchase",
            result="approval",
            detail={
                "order_id": order.id,
                "issue_id": issue.id,
                "kind": issue.kind,
                "amount": float(amount),
                "reason": "evidence_or_amount_not_eligible_for_auto_refund",
            },
        )
        db.commit()
        return {"mode": "dispute", "refund_id": refund.id, "package": package}

    return attempt_refund(
        db,
        order,
        amount=amount,
        reason=reason,
        evidence={"issue_id": issue.id, "confidence": issue.confidence, "evidence": issue.evidence or {}},
        issue=issue,
    )


def attempt_refund(
    db: Session,
    order: Order,
    *,
    amount,
    reason: str,
    evidence: dict[str, Any],
    issue: OrderIssue | None = None,
) -> dict[str, Any]:
    tx = db.scalar(
        select(Transaction).where(Transaction.order_id == order.id, Transaction.status.in_(("succeeded", "refunded")))
    )
    if not tx:
        return {"mode": "error", "message_ka": "გადახდილი ტრანზაქცია ვერ მოიძებნა."}

    refund = Refund(
        order_id=order.id,
        transaction_id=tx.id,
        amount=money(amount),
        currency=order.currency,
        status="proposed",
        reason=reason,
        evidence=evidence,
        is_sandbox=True,
    )
    db.add(refund)
    db.flush()

    try:
        provider = get_provider(db, tx.provider)
        result = provider.refund(tx.provider_ref, float(amount), reason)
        refund.provider_ref = result.provider_ref
        refund.status = {"confirmed": "confirmed", "pending": "awaiting_provider", "failed": "failed"}.get(
            result.status, "awaiting_provider"
        )
        refund.evidence = {**evidence, "provider_result": result.raw, "sandbox": True}
        if refund.status == "confirmed":
            refund.confirmed_at = utcnow()
            if D(amount) >= D(order.total):
                order.status = "refunded"
    except ProviderNotConfigured as exc:
        refund.status = "failed"
        refund.evidence = {**evidence, "error": str(exc)}
    except Exception as exc:  # provider error: keep it unresolved, never claim success
        refund.status = "awaiting_provider"
        refund.evidence = {**evidence, "error": str(exc)}

    if issue:
        issue.status = "refund_confirmed" if refund.status == "confirmed" else "refund_processing"
    db.flush()
    audit.log(
        db,
        family_id=order.family_id,
        actor="payment_provider" if refund.status == "confirmed" else "post_purchase_monitor",
        actor_type="provider" if refund.status == "confirmed" else "system",
        action="sandbox_refund",
        rule="refund",
        result="allow" if refund.status == "confirmed" else "info",
        detail={
            "order_id": order.id,
            "refund_id": refund.id,
            "amount": float(refund.amount),
            "status": refund.status,
            "is_sandbox": True,
            "provider_ref": refund.provider_ref,
        },
    )
    db.commit()
    return {
        "mode": "auto_refund",
        "refund_id": refund.id,
        "status": refund.status,
        "amount": money(refund.amount),
        "sandbox": True,
        "message_ka": (
            "სანდბოქსის დაბრუნება დადასტურებულია პროვაიდერის მიერ."
            if refund.status == "confirmed"
            else "დაბრუნება გაგზავნილია და ელოდება პროვაიდერის დადასტურებას."
        ),
    }


def report_issue(
    db: Session,
    order: Order,
    *,
    kind: str,
    description: str = "",
    affected_item: str | None = None,
    evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if kind not in USER_REPORT_KINDS:
        return {"ok": False, "error": "invalid_kind", "message_ka": "უცნობი პრობლემის ტიპი."}
    if order.status not in ("completed", "refunded"):
        return {"ok": False, "error": "order_not_completed", "message_ka": "პრობლემის შეტყობინება მხოლოდ დასრულებულ შეკვეთაზეა შესაძლებელი."}
    issue = OrderIssue(
        order_id=order.id,
        kind=kind,
        source="user",
        confidence="user_claim",
        evidence={
            "description": description,
            "affected_item": affected_item,
            "user_evidence": evidence or {},
            "source": "user report",
        },
        description_ka=description or KIND_LABELS_KA.get(kind, kind),
    )
    db.add(issue)
    db.flush()
    audit.log(
        db,
        family_id=order.family_id,
        actor="user",
        actor_type="user",
        action="issue_reported",
        rule="post_purchase",
        result="flag",
        detail={"order_id": order.id, "issue_id": issue.id, "kind": kind, "confidence": "user_claim"},
    )
    db.commit()
    resolution = resolve_issue(db, order, issue)
    return {
        "ok": True,
        "issue_id": issue.id,
        "confidence": "user_claim",
        "resolution": resolution,
        "message_ka": "მომხმარებლის განაცხადი დაფიქსირდა. ავტომატური დაბრუნება მხოლოდ დადასტურებული მტკიცებულებით ხდება.",
    }


def resolve_open_issues(db: Session, order: Order) -> list[dict[str, Any]]:
    results = []
    for issue in db.scalars(select(OrderIssue).where(OrderIssue.order_id == order.id, OrderIssue.status == "open")):
        results.append({"issue_id": issue.id, **resolve_issue(db, order, issue)})
    return results


def order_payload_light(db: Session, order: Order) -> dict[str, Any]:
    return {
        "id": order.id,
        "status": order.status,
        "total": money(order.total),
        "tracking": _timeline(db, order),
    }
