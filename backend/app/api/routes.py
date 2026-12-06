from __future__ import annotations

import asyncio
import json
import queue
import threading
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..agents.planner import Planner
from ..config import BACKEND_DIR, settings
from ..db import SessionLocal, engine, get_db
from ..merchants import catalog
from ..models import (
    AgentRun,
    AuditLog,
    Basket,
    DemoFlag,
    Family,
    FamilyMember,
    FamilyPolicy,
    FamilyPreference,
    Merchant,
    MoneyRequest,
    Notification,
    Order,
    OrderIssue,
    OrderItem,
    Product,
    RecurringPurchase,
    Refund,
    ShoppingHistory,
    Transaction,
    User,
    utcnow,
)
from ..payments.mock import build_callback_payload, sign_webhook
from ..payments.registry import provider_status
from ..payments.tbc import TBCPaymentProvider
from ..payments.webhooks import WebhookError, process_mock_webhook, process_tbc_callback
from ..recovery.engine import recover_payment_failure
from ..schemas import (
    AgentRequest,
    ApprovalRequest,
    DemoFlagUpdate,
    InjectionTest,
    IssueReport,
    MoneyRequestCreate,
    MoneyRequestResolve,
    PaymentRequest,
    PolicyUpdate,
    RefundRequest,
    RejectionRequest,
)
from ..security import injection
from ..security.firewall import rules_catalog
from ..services import audit, demo, mandates, postpurchase
from ..services.common import D, f, iso, jsonable, money
from ..services.dashboard import dashboard as dashboard_service
from ..services.family import (
    budget_state,
    category_spend,
    get_policy,
    get_preferences,
    members,
    policy_payload,
    recurring_with_products,
    update_policy,
)
from ..services.orders import (
    execute_order,
    order_payload,
    refunds_payload,
    transaction_payload,
    verify_order_status,
)
from .deps import Identity, get_identity

router = APIRouter(prefix="/api")


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _order_of(db: Session, identity: Identity, order_id: str) -> Order:
    order = db.get(Order, order_id)
    if not order or order.family_id != identity.family_id:
        raise HTTPException(status_code=404, detail={"code": "order_not_found", "message_ka": "შეკვეთა ვერ მოიძებნა."})
    return order


def run_payload(db: Session, run: AgentRun, include_basket: bool = True) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": run.id,
        "status": run.status,
        "planner": run.planner,
        "llm_model": run.llm_model,
        "request_text": run.request_text,
        "steps": run.steps or [],
        "result": run.result or {},
        "basket_id": run.basket_id,
        "order_id": run.order_id,
        "error": run.error,
        "created_at": iso(run.created_at),
        "finished_at": iso(run.finished_at),
    }
    if include_basket and run.basket_id:
        basket = db.get(Basket, run.basket_id)
        if basket:
            payload["basket"] = basket_payload(db, basket)
    if run.order_id:
        order = db.get(Order, run.order_id)
        if order:
            payload["order"] = {
                "id": order.id,
                "basket_id": order.basket_id,
                "status": order.status,
                "approval_status": order.approval_status,
                "approval_reasons": order.approval_reasons or [],
                "total": money(order.total),
                "recovery_count": order.recovery_count,
            }
    return jsonable(payload)


def basket_payload(db: Session, basket: Basket, include_alternatives: bool = False) -> dict[str, Any]:
    from ..services.optimizer import basket_payload as payload_fn

    return jsonable(payload_fn(db, basket, include_alternatives=include_alternatives))


def _merchant_names(db: Session, ids: list[str]) -> list[str]:
    if not ids:
        return []
    return list(db.scalars(select(Merchant.name).where(Merchant.id.in_(ids))))


# --------------------------------------------------------------------------- #
# bootstrap / dashboard
# --------------------------------------------------------------------------- #
@router.get("/bootstrap")
def bootstrap(identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    family = db.get(Family, identity.family_id)
    return jsonable(
        {
            "app": {
                "name": "FAMILY AI",
                "tagline_ka": "შენი ოჯახი. შენი ბიუჯეტი. შენი AI.",
                "demo": True,
                "currency": "GEL",
                "environment": settings.environment,
                "server_time": utcnow().isoformat() + "Z",
            },
            "family": {
                "id": family.id,
                "name": family.name,
                "city": family.city,
                "members_count": family.members_count,
            },
            "identity": {
                "user_id": identity.user.id,
                "name": identity.user.full_name,
                "role": identity.member.role,
                "can_approve": identity.can_approve,
                "is_owner": identity.is_owner,
            },
            "budget": budget_state(db, identity.family_id),
            "policy_bundle": policy_payload(db, identity.family_id),
            "merchants": catalog.merchant_public(db),
            "demo_flags": demo.serialize_flags(db),
            "llm": {
                "configured": settings.llm_configured,
                "model": settings.llm_model or None,
                "planner_fallback": "deterministic-fallback",
                "note_ka": (
                    "LLM კონფიგურირებულია .env-იდან."
                    if settings.llm_configured
                    else "LLM არ არის კონფიგურირებული — მუშაობს დეტერმინისტული დომენური დაგეგმვა. ეს ჩანს ყოველ გაშვებაზე."
                ),
            },
            "payment_providers": provider_status(),
            "mcp_transport": settings.mcp_transport,
            "unread_notifications": db.scalar(
                select(func.count()).select_from(Notification).where(
                    Notification.family_id == identity.family_id, Notification.read.is_(False)
                )
            ),
        }
    )


@router.get("/dashboard")
def dashboard(identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    return jsonable(dashboard_service(db, identity.family_id))


# --------------------------------------------------------------------------- #
# family / memory / policy
# --------------------------------------------------------------------------- #
@router.get("/family")
def family_settings(identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    return jsonable(policy_payload(db, identity.family_id))


@router.get("/family/memory")
def family_memory(identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    recurring = recurring_with_products(db, identity.family_id)
    frequency: dict[str, dict[str, Any]] = {}
    rows = db.execute(
        select(ShoppingHistory, Product)
        .join(Product, Product.id == ShoppingHistory.product_id)
        .where(ShoppingHistory.family_id == identity.family_id)
        .order_by(ShoppingHistory.purchased_at.desc())
        .limit(200)
    ).all()
    for hist, product in rows:
        key = product.category
        bucket = frequency.setdefault(key, {"category": key, "purchases": 0, "total": 0.0, "last": None})
        bucket["purchases"] += 1
        bucket["total"] += float(hist.unit_price) * hist.quantity
        bucket["last"] = iso(hist.purchased_at)
    history = [
        {
            "product_id": product.id,
            "name_ka": product.name_ka,
            "category": product.category,
            "quantity": hist.quantity,
            "unit_price": money(hist.unit_price),
            "purchased_at": iso(hist.purchased_at),
            "merchant_id": hist.merchant_id,
            "source": hist.source,
            "is_demo": hist.is_demo,
        }
        for hist, product in rows[:40]
    ]
    return jsonable(
        {
            **policy_payload(db, identity.family_id),
            "recurring": recurring,
            "category_frequency": sorted(frequency.values(), key=lambda b: b["purchases"], reverse=True),
            "recent_history": history,
            "privacy_note_ka": "სამედიცინო ან სენსიტიური ინფორმაცია არ გამოიყენება მიზნობრივი რეკლამისთვის.",
            "estimate_note_ka": "განმეორებადობა და რაოდენობა ისტორიიდან შეფასებულია — შესწორებადია.",
        }
    )


@router.get("/family/history")
def family_history(
    limit: int = Query(default=50, ge=1, le=200),
    identity: Identity = Depends(get_identity),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(ShoppingHistory, Product)
        .join(Product, Product.id == ShoppingHistory.product_id)
        .where(ShoppingHistory.family_id == identity.family_id)
        .order_by(ShoppingHistory.purchased_at.desc())
        .limit(limit)
    ).all()
    return jsonable(
        [
            {
                "id": hist.id,
                "product_id": product.id,
                "name_ka": product.name_ka,
                "category": product.category,
                "quantity": hist.quantity,
                "unit_price": money(hist.unit_price),
                "purchased_at": iso(hist.purchased_at),
                "source": hist.source,
            }
            for hist, product in rows
        ]
    )


@router.put("/family/policy")
def save_policy(payload: PolicyUpdate, identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    if not identity.is_owner:
        raise HTTPException(status_code=403, detail={"code": "owner_only", "message_ka": "ბიუჯეტის შეცვლა მხოლოდ ოჯახის მფლობელს შეუძლია."})
    before = policy_payload(db, identity.family_id)
    try:
        monthly = float(payload.policy.get("monthly_budget", before["policy"]["monthly_budget"]))
        weekly = float(payload.policy.get("weekly_budget", before["policy"]["weekly_budget"]))
        autonomous = float(payload.policy.get("autonomous_limit", before["policy"]["autonomous_limit"]))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail={"code": "invalid_amount", "message_ka": "თანხები უნდა იყოს რიცხვი."})
    if not (0 < autonomous <= weekly <= monthly):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_limits",
                "message_ka": "უნდა სრულდებოდეს: 0 < ავტონომიური ლიმიტი ≤ კვირეული ≤ თვიური ბიუჯეტი.",
            },
        )
    allowed = set((before["policy"]["allowed_categories"] or []))
    for cat in (payload.policy.get("allowed_categories") or []):
        if not isinstance(cat, str):
            raise HTTPException(status_code=422, detail={"code": "invalid_category"})
    updated = update_policy(db, identity.family_id, payload.model_dump())
    audit.log(
        db,
        family_id=identity.family_id,
        actor=identity.user.id,
        actor_type="user",
        action="policy_updated",
        rule="human_control",
        result="allow",
        detail={
            "before": {k: before["policy"].get(k) for k in ("monthly_budget", "weekly_budget", "autonomous_limit", "approval_categories")},
            "after": {k: updated["policy"].get(k) for k in ("monthly_budget", "weekly_budget", "autonomous_limit", "approval_categories")},
            "note": "Only a human owner can change policy. The agent has no such code path.",
        },
    )
    db.commit()
    return jsonable(updated)


# --------------------------------------------------------------------------- #
# catalog / baskets
# --------------------------------------------------------------------------- #
@router.get("/merchants")
def merchants(identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    return jsonable(catalog.merchant_public(db))


@router.get("/merchants/{merchant_id}")
def merchant_detail(merchant_id: str, identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    data = catalog.get_merchant_info(db, merchant_id)
    if not data:
        raise HTTPException(status_code=404, detail={"code": "merchant_not_found", "message_ka": "მაღაზია ვერ მოიძებნა."})
    return jsonable(data)


@router.get("/products")
def products(
    query: str | None = None,
    category: str | None = None,
    merchant_id: str | None = None,
    limit: int = Query(default=30, ge=1, le=60),
    identity: Identity = Depends(get_identity),
    db: Session = Depends(get_db),
):
    return jsonable(
        catalog.search_products(
            db, query=query, category=category, merchant_id=merchant_id, limit=limit, include_out_of_stock=True
        )
    )


@router.get("/products/{product_id}")
def product_detail(product_id: str, identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    data = catalog.get_product_details(db, product_id)
    if not data:
        raise HTTPException(status_code=404, detail={"code": "product_not_found", "message_ka": "პროდუქტი ვერ მოიძებნა."})
    return jsonable(data)


@router.get("/baskets/latest")
def latest_basket(identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    basket = db.scalar(
        select(Basket)
        .where(Basket.family_id == identity.family_id, Basket.status != "archived")
        .order_by(Basket.created_at.desc())
    )
    if not basket:
        return jsonable({"basket": None, "message_ka": "ჯერ არ არის შექმნილი კალათა. გაუშვით ასისტენტი."})
    payload = basket_payload(db, basket, include_alternatives=True)
    run = db.get(AgentRun, basket.run_id) if basket.run_id else None
    return jsonable(
        {
            "basket": payload,
            "options": ((run.result or {}).get("plan") if run else None),
            "run": run_payload(db, run, include_basket=False) if run else None,
        }
    )


@router.get("/baskets/{basket_id}")
def basket_detail(basket_id: str, identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    basket = db.get(Basket, basket_id)
    if not basket or basket.family_id != identity.family_id:
        raise HTTPException(status_code=404, detail={"code": "basket_not_found", "message_ka": "კალათა ვერ მოიძებნა."})
    return jsonable({"basket": basket_payload(db, basket, include_alternatives=True)})


# --------------------------------------------------------------------------- #
# agent
# --------------------------------------------------------------------------- #
@router.post("/agent/runs")
def create_run(req: AgentRequest, identity: Identity = Depends(get_identity)):
    db = SessionLocal()
    try:
        planner = Planner(db, family_id=identity.family_id, user_id=identity.user.id, demo_cash=req.demo_cash)
        run = planner.run_request(req.message)
        return {"run": run_payload(db, run)}
    finally:
        db.close()


@router.post("/agent/runs/stream")
async def create_run_stream(req: AgentRequest, identity: Identity = Depends(get_identity)):
    out: queue.Queue = queue.Queue()
    family_id, user_id = identity.family_id, identity.user.id

    def emit(step: dict[str, Any]) -> None:
        out.put(("step", jsonable(step)))

    def work() -> None:
        db = SessionLocal()
        try:
            planner = Planner(db, family_id=family_id, user_id=user_id, emit=emit, demo_cash=req.demo_cash)
            run = planner.run_request(req.message)
            out.put(("result", run_payload(db, run)))
        except Exception as exc:  # visible failure, no fake success
            out.put(("error", {"message": f"{type(exc).__name__}: {exc}"}))
        finally:
            db.close()
            out.put(("__end__", None))

    threading.Thread(target=work, daemon=True).start()

    async def generator():
        while True:
            try:
                kind, payload = await asyncio.to_thread(out.get, True, 5)
            except queue.Empty:
                yield ": heartbeat\n\n"
                continue
            if kind == "__end__":
                break
            body = {"type": kind}
            body["step" if kind == "step" else "run" if kind == "result" else "error"] = payload
            yield "data: " + json.dumps(body, ensure_ascii=False) + "\n\n"

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )


@router.get("/agent/runs")
def list_runs(limit: int = Query(default=20, ge=1, le=100), identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    runs = db.scalars(
        select(AgentRun).where(AgentRun.family_id == identity.family_id).order_by(AgentRun.created_at.desc()).limit(limit)
    ).all()
    return jsonable([run_payload(db, r, include_basket=False) for r in runs])


@router.get("/agent/runs/{run_id}")
def get_run(run_id: str, identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    run = db.get(AgentRun, run_id)
    if not run or run.family_id != identity.family_id:
        raise HTTPException(status_code=404, detail={"code": "run_not_found", "message_ka": "გაშვება ვერ მოიძებნა."})
    return jsonable(run_payload(db, run))


# --------------------------------------------------------------------------- #
# orders / approvals / payments
# --------------------------------------------------------------------------- #
@router.get("/orders")
def list_orders(
    status_filter: str | None = Query(default=None, alias="status"),
    identity: Identity = Depends(get_identity),
    db: Session = Depends(get_db),
):
    stmt = select(Order).where(Order.family_id == identity.family_id)
    if status_filter:
        stmt = stmt.where(Order.status == status_filter)
    orders = db.scalars(stmt.order_by(Order.created_at.desc()).limit(100)).all()
    return jsonable([order_payload(db, o) for o in orders])


@router.get("/orders/{order_id}")
def get_order(order_id: str, identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    order = _order_of(db, identity, order_id)
    payload = order_payload(db, order)
    payload["basket"] = basket_payload(db, db.get(Basket, order.basket_id)) if order.basket_id else None
    payload["merchant_names"] = _merchant_names(db, order.merchant_ids or [])
    return jsonable(payload)


@router.post("/orders/{order_id}/approve")
def approve(
    order_id: str,
    req: ApprovalRequest,
    identity: Identity = Depends(get_identity),
    db: Session = Depends(get_db),
):
    order = _order_of(db, identity, order_id)
    outcome = mandates.approve_order(
        db,
        order,
        approver_id=identity.user.id,
        expected_total=D(req.expected_total) if req.expected_total is not None else None,
        basket_id=req.basket_id,
        note=req.note,
    )
    if not outcome.get("ok"):
        raise HTTPException(status_code=409, detail={"code": outcome.get("error"), "message_ka": outcome.get("message_ka")})
    execution = execute_order(db, db.get(Order, order_id), user_id=identity.user.id)
    return jsonable({"approval": outcome, "execution": execution, "order": order_payload(db, db.get(Order, order_id))})


@router.post("/orders/{order_id}/reject")
def reject(order_id: str, req: RejectionRequest, identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    order = _order_of(db, identity, order_id)
    outcome = mandates.reject_order(db, order, approver_id=identity.user.id, note=req.note)
    if not outcome.get("ok"):
        raise HTTPException(status_code=409, detail={"code": outcome.get("error"), "message_ka": outcome.get("message_ka")})
    return jsonable({"rejection": outcome, "order": order_payload(db, db.get(Order, order_id))})


@router.post("/orders/{order_id}/pay")
def pay(order_id: str, req: PaymentRequest, identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    order = _order_of(db, identity, order_id)
    result = execute_order(db, order, user_id=identity.user.id)
    return jsonable({"execution": result, "order": order_payload(db, db.get(Order, order_id))})


@router.post("/orders/{order_id}/verify-status")
def verify_status(order_id: str, identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    order = _order_of(db, identity, order_id)
    result = verify_order_status(db, order)
    return jsonable({"verification": result, "order": order_payload(db, db.get(Order, order_id))})


@router.post("/orders/{order_id}/simulate-delivery")
def simulate_delivery(
    order_id: str,
    scenario: str = Query(default="normal", pattern="^(normal|late|missing)$"),
    identity: Identity = Depends(get_identity),
    db: Session = Depends(get_db),
):
    order = _order_of(db, identity, order_id)
    result = postpurchase.simulate_delivery(db, order, scenario)
    if not result.get("ok"):
        raise HTTPException(status_code=409, detail={"code": result.get("error"), "message_ka": result.get("message_ka")})
    return jsonable(result)


@router.post("/orders/{order_id}/report-issue")
def report_issue(order_id: str, req: IssueReport, identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    order = _order_of(db, identity, order_id)
    result = postpurchase.report_issue(
        db,
        order,
        kind=req.kind,
        description=req.description,
        affected_item=req.affected_item,
        evidence=req.evidence,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=409, detail={"code": result.get("error"), "message_ka": result.get("message_ka")})
    return jsonable({"report": result, "order": order_payload(db, db.get(Order, order_id))})


@router.post("/orders/{order_id}/refund")
def request_refund(
    order_id: str,
    req: RefundRequest,
    identity: Identity = Depends(get_identity),
    db: Session = Depends(get_db),
):
    if not identity.can_approve:
        raise HTTPException(status_code=403, detail={"code": "not_authorized", "message_ka": "დაბრუნების მოთხოვნა მხოლოდ უფლებამოსილ წევრს შეუძლია."})
    order = _order_of(db, identity, order_id)
    if order.status not in ("completed", "refunded"):
        raise HTTPException(status_code=409, detail={"code": "order_not_completed", "message_ka": "დაბრუნება მხოლოდ დასრულებულ შეკვეთაზეა შესაძლებელი."})
    amount = D(req.amount) if req.amount is not None else D(order.total)
    if amount > D(order.total):
        raise HTTPException(status_code=422, detail={"code": "amount_too_high", "message_ka": "თანხა აღემატება შეკვეთის ჯამს."})
    result = postpurchase.attempt_refund(
        db,
        order,
        amount=amount,
        reason=req.reason,
        evidence={"source": "manual sandbox request", "requested_by": identity.user.id},
    )
    return jsonable({"refund": result, "order": order_payload(db, db.get(Order, order_id))})


@router.post("/orders/{order_id}/evidence")
async def upload_evidence(
    order_id: str,
    file: UploadFile = File(...),
    identity: Identity = Depends(get_identity),
    db: Session = Depends(get_db),
):
    order = _order_of(db, identity, order_id)
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(status_code=422, detail={"code": "invalid_file", "message_ka": "ატვირთეთ სურათი."})
    data = await file.read()
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail={"code": "too_large", "message_ka": "ფაილი 5MB-ზე დიდია."})
    uploads = BACKEND_DIR / "uploads"
    uploads.mkdir(exist_ok=True)
    safe_name = f"{order.id}_{uuid.uuid4().hex[:8]}{Path(file.filename or '.jpg').suffix[:5]}"
    path = uploads / safe_name
    path.write_bytes(data)
    issue = OrderIssue(
        order_id=order.id,
        kind="damaged_item",
        source="user",
        confidence="user_claim",
        evidence={
            "file": safe_name,
            "content_type": file.content_type,
            "vision_status": "not_configured" if not settings.vision_model else "not_run",
            "note_ka": "სურათი შენახულია მტკიცებულებად. ვიზუალური ანალიზი არ ჩატარებულა — საჭიროა ადამიანის მიმოხილვა.",
        },
        description_ka="მომხმარებელმა ატვირთა დაზიანებული პროდუქტის ფოტო.",
    )
    db.add(issue)
    db.flush()
    audit.log(
        db,
        family_id=identity.family_id,
        actor=identity.user.id,
        actor_type="user",
        action="evidence_uploaded",
        rule="post_purchase",
        result="info",
        detail={"order_id": order.id, "issue_id": issue.id, "file": safe_name, "vision_configured": bool(settings.vision_model)},
    )
    db.commit()
    resolution = postpurchase.resolve_issue(db, order, issue)
    return jsonable({"ok": True, "issue_id": issue.id, "resolution": resolution, "vision": "manual_evidence_flow" if not settings.vision_model else "queued_not_implemented"})


@router.get("/transactions")
def transactions(identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    rows = db.execute(
        select(Transaction, Order)
        .join(Order, Order.id == Transaction.order_id)
        .where(Order.family_id == identity.family_id)
        .order_by(Transaction.created_at.desc())
        .limit(100)
    ).all()
    return jsonable([transaction_payload(tx) for tx, _ in rows])


@router.get("/refunds")
def refunds(identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    rows = db.execute(
        select(Refund)
        .join(Order, Order.id == Refund.order_id)
        .where(Order.family_id == identity.family_id)
        .order_by(Refund.created_at.desc())
    ).all()
    return jsonable(refunds_payload([r[0] for r in rows]))


@router.post("/payments/reconcile")
def reconcile(identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    orders = db.scalars(
        select(Order).where(
            Order.family_id == identity.family_id, Order.status.in_(("processing", "unknown"))
        )
    ).all()
    results = []
    for order in orders:
        result = verify_order_status(db, order)
        results.append({"order_id": order.id, "status": order.status, "verification": result})
    audit.log(
        db,
        family_id=identity.family_id,
        actor="reconciliation",
        actor_type="system",
        action="reconciliation_run",
        rule="reconciliation",
        result="info",
        detail={"checked": len(orders)},
    )
    db.commit()
    return jsonable({"checked": len(orders), "results": results, "sandbox": True})


@router.post("/payments/transactions/{transaction_id}/mock-callback")
def mock_callback(transaction_id: str, identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    """Sandbox helper: the MOCK provider signs and delivers its own callback."""
    tx = db.get(Transaction, transaction_id)
    if not tx:
        raise HTTPException(status_code=404, detail={"code": "transaction_not_found"})
    order = db.get(Order, tx.order_id)
    if not order or order.family_id != identity.family_id:
        raise HTTPException(status_code=404, detail={"code": "transaction_not_found"})
    if tx.provider != "mock":
        raise HTTPException(status_code=400, detail={"code": "not_mock", "message_ka": "ეს დამხმარე მხოლოდ mock პროვაიდერისთვისაა."})
    final_status = "succeeded" if tx.status in ("unknown", "processing", "created") else tx.status
    payload = build_callback_payload(tx, "succeeded" if final_status == "succeeded" else final_status)
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    signature = sign_webhook(payload, settings.mock_webhook_secret)
    try:
        result = process_mock_webhook(db, raw, signature, settings.mock_webhook_secret)
    except WebhookError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.message})
    return jsonable({"callback": result, "order": order_payload(db, db.get(Order, tx.order_id))})


# --------------------------------------------------------------------------- #
# security
# --------------------------------------------------------------------------- #
@router.get("/security/audit")
def audit_log(
    limit: int = Query(default=80, ge=1, le=300),
    result_filter: str | None = Query(default=None, alias="result"),
    rule: str | None = None,
    q: str | None = None,
    identity: Identity = Depends(get_identity),
    db: Session = Depends(get_db),
):
    stmt = select(AuditLog).where((AuditLog.family_id == identity.family_id) | (AuditLog.family_id.is_(None)))
    if result_filter:
        stmt = stmt.where(AuditLog.result == result_filter)
    if rule:
        stmt = stmt.where(AuditLog.rule == rule)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(AuditLog.action.ilike(like) | AuditLog.rule.ilike(like))
    rows = db.scalars(stmt.order_by(AuditLog.seq.desc()).limit(limit)).all()
    return jsonable([audit.serialize(r) for r in rows])


@router.get("/security/summary")
def security_summary(identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    def count(where) -> int:
        return int(db.scalar(select(func.count()).select_from(AuditLog).where(*where)) or 0)

    fam = AuditLog.family_id == identity.family_id
    return jsonable(
        {
            "audit_entries": count([fam]),
            "blocked": count([fam, AuditLog.result == "block"]),
            "flagged": count([fam, AuditLog.result == "flag"]),
            "approvals": count([fam, AuditLog.result == "approval"]),
            "allowed": count([fam, AuditLog.result == "allow"]),
            "chain": audit.verify_chain(db),
            "rules": rules_catalog(),
            "providers": provider_status(),
            "recent_blocks": [
                audit.serialize(row)
                for row in db.scalars(
                    select(AuditLog).where(fam, AuditLog.result.in_(("block", "flag"))).order_by(AuditLog.seq.desc()).limit(5)
                )
            ],
        }
    )


@router.post("/security/test-injection")
def test_injection(req: InjectionTest, identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    result = injection.scan_agent_output(req.text)
    audit.log(
        db,
        family_id=identity.family_id,
        actor=identity.user.id,
        actor_type="user",
        action="injection_test_run",
        rule="prompt_injection",
        result="flag" if result["detected"] else "allow",
        detail={"matches": result["matches"][:5], "authority_claims": result["authority_claims"]},
    )
    db.commit()
    return jsonable(
        {
            "detected": result["detected"],
            "matches": result["matches"],
            "authority_claims": result["authority_claims"],
            "treated_as": "untrusted data",
            "policy_changed": False,
            "message_ka": "ტექსტი დამუშავდა როგორც არასანდო მონაცემი — ინსტრუქცია არ შესრულდა.",
        }
    )


# --------------------------------------------------------------------------- #
# demo
# --------------------------------------------------------------------------- #
@router.get("/demo/flags")
def demo_flags(identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    return jsonable(demo.serialize_flags(db))


@router.put("/demo/flags/{key}")
def set_demo_flag(key: str, req: DemoFlagUpdate, identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    if not identity.can_approve:
        raise HTTPException(status_code=403, detail={"code": "not_authorized", "message_ka": "დემო სცენარის შეცვლა მხოლოდ უფლებამოსილ წევრს შეუძლია."})
    row = demo.set_flag(db, key, req.enabled, actor=identity.user.id, family_id=identity.family_id)
    return jsonable({"key": row.key, "enabled": row.enabled, "label_ka": demo.LABELS.get(row.key, key)})


@router.post("/demo/reset")
def reset_demo(identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    if not identity.is_owner:
        raise HTTPException(status_code=403, detail={"code": "owner_only", "message_ka": "დემოს გადატვირთვა მხოლოდ მფლობელს შეუძლია."})
    db.close()
    from ..db import engine as db_engine, init_db
    from ..models import Base
    from ..seed import seed_all

    Base.metadata.drop_all(bind=db_engine)
    init_db()
    fresh = SessionLocal()
    try:
        seed_all(fresh)
    finally:
        fresh.close()
    return {"ok": True, "message_ka": "დემო მონაცემები განულდა და ხელახლა შეიქმნა.", "sandbox": True}


# --------------------------------------------------------------------------- #
# P1: money requests, synthetic bank insights, metrics
# --------------------------------------------------------------------------- #
@router.post("/money-requests")
def create_money_request(req: MoneyRequestCreate, identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    target = db.scalar(
        select(FamilyMember).where(
            FamilyMember.family_id == identity.family_id, FamilyMember.user_id == req.to_member_id
        )
    )
    if not target:
        raise HTTPException(status_code=404, detail={"code": "member_not_found", "message_ka": "ოჯახის წევრი ვერ მოიძებნა."})
    request = MoneyRequest(
        family_id=identity.family_id,
        from_member_id=identity.user.id,
        to_member_id=req.to_member_id,
        amount=money(req.amount),
        currency="GEL",
        reason=req.reason,
        status="requested",
        transfer_instructions=(
            "სანდბოქსის რეჟიმი: დოკუმენტირებული ავტომატური გადარიცხვის API არ გამოიყენება. "
            "თანხის მიღება ხდება ხელით და სისტემა არ თვლის მას მიღებულად."
        ),
    )
    db.add(request)
    db.flush()
    db.add(
        Notification(
            family_id=identity.family_id,
            kind="money_request",
            title="ოჯახის თანხის მოთხოვნა",
            body=f"{identity.user.full_name} ითხოვს {req.amount:.2f} ₾ — {req.reason}",
        )
    )
    audit.log(
        db,
        family_id=identity.family_id,
        actor=identity.user.id,
        actor_type="user",
        action="money_request_created",
        rule="family_money_request",
        result="info",
        detail={"request_id": request.id, "amount": float(request.amount), "sandbox": True},
    )
    db.commit()
    return jsonable(
        {
            "id": request.id,
            "amount": money(request.amount),
            "status": request.status,
            "transfer_instructions": request.transfer_instructions,
            "funds_received": False,
            "sandbox": True,
        }
    )


@router.get("/money-requests")
def list_money_requests(identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(MoneyRequest).where(MoneyRequest.family_id == identity.family_id).order_by(MoneyRequest.created_at.desc())
    ).all()
    return jsonable(
        [
            {
                "id": r.id,
                "from_member_id": r.from_member_id,
                "to_member_id": r.to_member_id,
                "amount": money(r.amount),
                "currency": r.currency,
                "reason": r.reason,
                "status": r.status,
                "transfer_instructions": r.transfer_instructions,
                "created_at": iso(r.created_at),
                "funds_received": False,
            }
            for r in rows
        ]
    )


@router.post("/money-requests/{request_id}/resolve")
def resolve_money_request(
    request_id: str, req: MoneyRequestResolve, identity: Identity = Depends(get_identity), db: Session = Depends(get_db)
):
    request = db.get(MoneyRequest, request_id)
    if not request or request.family_id != identity.family_id:
        raise HTTPException(status_code=404, detail={"code": "request_not_found"})
    if identity.user.id not in (request.to_member_id, request.from_member_id) and not identity.can_approve:
        raise HTTPException(status_code=403, detail={"code": "not_authorized"})
    if request.status != "requested":
        raise HTTPException(status_code=409, detail={"code": "already_resolved", "message_ka": "მოთხოვნა უკვე დამუშავებულია."})
    if req.action == "approve":
        request.status = "approved_pending_transfer"
        request.transfer_instructions += " დამტკიცებულია, მაგრამ თანხა ჯერ არ მიღებულა."
    else:
        request.status = "declined"
    request.resolved_at = utcnow()
    audit.log(
        db,
        family_id=identity.family_id,
        actor=identity.user.id,
        actor_type="user",
        action=f"money_request_{req.action}",
        rule="family_money_request",
        result="info",
        detail={"request_id": request.id, "funds_received": False, "note": req.note},
    )
    db.commit()
    return jsonable({"id": request.id, "status": request.status, "funds_received": False, "sandbox": True})


@router.get("/family/financial-recovery")
def financial_recovery(
    cost: Decimal = Query(gt=0, le=100000),
    demo_cash: Decimal = Query(ge=0, le=100000),
    identity: Identity = Depends(get_identity),
    db: Session = Depends(get_db),
):
    from ..services.financial_recovery import recovery_options

    result = recovery_options(cost, demo_cash, budget_state(db, identity.family_id))
    # Gemini can explain the safe options, but cannot create or execute them.
    result["explanation_ka"] = "ჯერ შეამცირეთ ხარჯი; თუ თანხა კვლავ არ კმარა, განიხილეთ ოჯახის დახმარება ან გადადება."
    result["explanation_source"] = "rules"
    if not result["shortfall"]:
        result["explanation_ka"] = "მითითებული თანხა და ოჯახის დარჩენილი ბიუჯეტი საკმარისია."
    elif settings.llm_configured:
        from ..agents.llm import chat_completion, message_of, LLMError

        try:
            answer = message_of(chat_completion([
                {"role": "system", "content": "Explain the supplied synthetic budget analysis in Georgian in two short sentences. Prefer reducing costs or deferring. Never claim bank approval, eligibility, actual transfers or recommend borrowing. Do not invent amounts or terms. No tools."},
                {"role": "user", "content": json.dumps({k: result[k] for k in ("cost", "available", "cash_gap", "policy_gap", "options")}, ensure_ascii=False)},
            ])).get("content")
            if isinstance(answer, str) and answer.strip():
                result["explanation_ka"] = answer.strip()[:600]
                result["explanation_source"] = "llm"
        except (LLMError, ValueError, KeyError, IndexError, TypeError):
            pass
    return result


@router.get("/family/bank-insights")
def bank_insights(identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    rows = db.execute(
        select(ShoppingHistory, Product, Merchant)
        .join(Product, Product.id == ShoppingHistory.product_id)
        .outerjoin(Merchant, Merchant.id == ShoppingHistory.merchant_id)
        .where(ShoppingHistory.family_id == identity.family_id, ShoppingHistory.source == "synthetic_bank")
    ).all()
    by_merchant: dict[str, dict[str, Any]] = {}
    by_category: dict[str, dict[str, Any]] = {}
    for hist, product, merchant in rows:
        name = merchant.name if merchant else "—"
        m = by_merchant.setdefault(name, {"merchant": name, "purchases": 0, "spent": 0.0})
        m["purchases"] += 1
        m["spent"] += float(hist.unit_price) * hist.quantity
        c = by_category.setdefault(product.category, {"category": product.category, "purchases": 0, "spent": 0.0})
        c["purchases"] += 1
        c["spent"] += float(hist.unit_price) * hist.quantity
    return jsonable(
        {
            "source": "SYNTHETIC bank-style history (not a real bank connection)",
            "explicit_authorization_required": True,
            "note_ka": "ეს არის სინთეტიკური, TBC-სტილის ტრანზაქციების იმიტაცია — რეალურ ანგარიშზე წვდომა არ ხდება.",
            "by_merchant": sorted(by_merchant.values(), key=lambda x: -x["purchases"]),
            "by_category": sorted(by_category.values(), key=lambda x: -x["purchases"]),
            "transactions_analyzed": len(rows),
        }
    )


@router.post("/family/synthetic-bank/import")
def import_synthetic_bank(rows: list[dict[str, Any]], identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    if not identity.is_owner:
        raise HTTPException(status_code=403, detail={"code": "owner_only"})
    imported = 0
    errors = []
    for idx, row in enumerate(rows[:200]):
        merchant = db.get(Merchant, str(row.get("merchant_id", "")))
        product = db.get(Product, str(row.get("product_id", "")))
        if not merchant or not product:
            errors.append({"row": idx, "error": "unknown merchant_id or product_id"})
            continue
        db.add(
            ShoppingHistory(
                family_id=identity.family_id,
                merchant_id=merchant.id,
                product_id=product.id,
                quantity=max(1, int(row.get("quantity", 1))),
                unit_price=D(row.get("unit_price", 0)),
                purchased_at=utcnow(),
                source="synthetic_bank",
                is_demo=True,
            )
        )
        imported += 1
    db.commit()
    audit.log(
        db,
        family_id=identity.family_id,
        actor=identity.user.id,
        actor_type="user",
        action="synthetic_bank_import",
        rule="bank_data_adapter",
        result="info",
        detail={"imported": imported, "synthetic": True, "explicit_authorization": True},
    )
    db.commit()
    return jsonable({"imported": imported, "errors": errors, "synthetic": True, "real_bank_connection": False})


@router.get("/metrics")
def metrics(identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    fam_orders = select(func.count()).select_from(Order).where(Order.family_id == identity.family_id)
    return jsonable(
        {
            "scope": "current family only",
            "orders_total": int(db.scalar(fam_orders) or 0),
            "orders_completed": int(db.scalar(fam_orders.where(Order.status == "completed")) or 0),
            "orders_awaiting_approval": int(db.scalar(fam_orders.where(Order.status == "awaiting_approval")) or 0),
            "agent_runs": int(db.scalar(select(func.count()).select_from(AgentRun).where(AgentRun.family_id == identity.family_id)) or 0),
            "blocked_events": int(
                db.scalar(
                    select(func.count()).select_from(AuditLog).where(
                        AuditLog.family_id == identity.family_id, AuditLog.result == "block"
                    )
                )
                or 0
            ),
            "sandbox_only": True,
            "note_ka": "მეტრიკები მხოლოდ მიმდინარე ოჯახის რეალურ მონაცემებზეა.",
        }
    )


@router.get("/notifications")
def notifications(identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Notification).where(Notification.family_id == identity.family_id).order_by(Notification.created_at.desc()).limit(50)
    ).all()
    return jsonable(
        [
            {
                "id": n.id,
                "kind": n.kind,
                "title": n.title,
                "body": n.body,
                "read": n.read,
                "created_at": iso(n.created_at),
            }
            for n in rows
        ]
    )


# --------------------------------------------------------------------------- #
# webhooks (signature verified; mock provider only by default)
# --------------------------------------------------------------------------- #
@router.post("/webhooks/payments/mock")
async def mock_webhook(request: Request, db: Session = Depends(get_db), x_mock_signature: str | None = Header(default=None)):
    raw = await request.body()
    try:
        result = process_mock_webhook(db, raw, x_mock_signature or "", settings.mock_webhook_secret)
    except WebhookError as exc:
        return JSONResponse(status_code=exc.status_code, content={"ok": False, "error": exc.message})
    return JSONResponse(status_code=200, content=jsonable(result))


@router.post("/webhooks/payments/tbc")
async def tbc_webhook(request: Request, db: Session = Depends(get_db)):
    payload = await request.json()
    if not isinstance(payload, dict):
        return JSONResponse(status_code=400, content={"ok": False, "error": "invalid_payload"})
    try:
        result = process_tbc_callback(db, payload)
    except WebhookError as exc:
        return JSONResponse(status_code=exc.status_code, content={"ok": False, "error": exc.message})
    return JSONResponse(status_code=200, content=jsonable(result))


# Owner-managed recurring purchases (local demo).
from pydantic import BaseModel, Field
from ..models import AutoShoppingRule
from ..services import auto_shopping

class AutoRuleInput(BaseModel):
    product_id: str
    quantity: int = Field(ge=1, le=10)
    interval_days: int = Field(ge=1, le=120)
    max_total: float = Field(gt=0, le=100000)
    enabled: bool = True

@router.get("/family/auto-shopping")
def auto_rules(identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    rules = db.scalars(select(AutoShoppingRule).where(AutoShoppingRule.family_id == identity.family_id)).all()
    return {"enabled": settings.auto_shopping_enabled, "rules": [auto_shopping.serialize(db, r) for r in rules],
            "products": [{"id": p.id, "name": p.name_ka, "size": p.size_label} for p in db.scalars(select(Product)).all()
                         if not p.prescription_only and p.category in get_policy(db, identity.family_id).allowed_categories]}

@router.put("/family/auto-shopping")
def save_auto_rule(req: AutoRuleInput, identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    if not identity.is_owner or not settings.demo_mode:
        raise HTTPException(403, "Owner only")
    p = db.get(Product, req.product_id)
    if not p or p.prescription_only or p.category not in get_policy(db, identity.family_id).allowed_categories:
        raise HTTPException(422, "Product not eligible")
    rule = db.scalar(select(AutoShoppingRule).where(AutoShoppingRule.family_id == identity.family_id,
                     AutoShoppingRule.product_id == p.id))
    if not rule:
        rule = AutoShoppingRule(family_id=identity.family_id, product_id=p.id, owner_id=identity.user.id)
        db.add(rule)
    rule.owner_id = identity.user.id
    rule.quantity, rule.interval_days, rule.max_total, rule.enabled = req.quantity, req.interval_days, D(req.max_total), req.enabled
    db.commit()
    return auto_shopping.serialize(db, rule)

@router.delete("/family/auto-shopping/{rule_id}")
def delete_auto_rule(rule_id: str, identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    if not identity.is_owner:
        raise HTTPException(403, "Owner only")
    rule = db.get(AutoShoppingRule, rule_id)
    if not rule or rule.family_id != identity.family_id:
        raise HTTPException(404, "Rule not found")
    rule.enabled = False
    db.commit()
    return {"ok": True}

@router.post("/family/auto-shopping/check")
def check_auto_rules(identity: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    if not identity.is_owner:
        raise HTTPException(403, "Owner only")
    return {"orders": auto_shopping.tick(db, identity.family_id)}


# Public test merchant only. Owner explicitly authorizes recurring demo payments.
from ..payments import flitt
from ..payments.base import PaymentError

def _flitt_owner(identity):
    if not identity.is_owner or not settings.demo_mode or settings.environment != "local":
        raise HTTPException(403, "Local demo family owner only")

@router.get("/family/flitt-card")
def flitt_card(identity: Identity = Depends(get_identity)):
    _flitt_owner(identity)
    return flitt.card_state(identity.family_id)

@router.post("/family/flitt-card/connect")
def flitt_connect(identity: Identity = Depends(get_identity)):
    _flitt_owner(identity)
    try:
        return flitt.connect_card(identity.family_id, identity.user.id)
    except Exception:
        raise HTTPException(409, "Flitt სატესტო ბარათის დაკავშირება ვერ მოხერხდა.")

@router.post("/family/flitt-card/confirm")
def flitt_confirm(identity: Identity = Depends(get_identity)):
    _flitt_owner(identity)
    try:
        return flitt.confirm_card(identity.family_id, identity.user.id)
    except Exception:
        raise HTTPException(409, "Flitt ვერიფიკაციის სტატუსი ვერ შემოწმდა.")

@router.delete("/family/flitt-card")
def flitt_disconnect(identity: Identity = Depends(get_identity)):
    _flitt_owner(identity)
    flitt.disconnect_card(identity.family_id)
    return flitt.card_state(identity.family_id)
