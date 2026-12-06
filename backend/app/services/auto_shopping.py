"""Local demo scheduler: exact catalog products only, no autonomous credit."""
from datetime import timedelta
from threading import Lock
from sqlalchemy import select, update
from ..config import settings
from ..models import AutoShoppingRule, AgentRun, FamilyMember, Order, OrderItem, Product, RecurringPurchase, utcnow
from ..services.family import get_policy, get_preferences, budget_state
from ..services.optimizer import optimize, save_basket
from ..services.orders import build_order, execute_order
from ..services.common import D, jsonable
from ..security.firewall import evaluate

LOCK = Lock()

def due_at(db, rule):
    rec = db.scalar(select(RecurringPurchase).where(RecurringPurchase.family_id == rule.family_id,
                    RecurringPurchase.product_id == rule.product_id))
    if rec and rec.last_purchased_at:
        interval = rule.interval_days
        if rec.confidence >= 0.65:
            interval = min(120, max(1, rec.avg_interval_days))
        return rec.last_purchased_at + timedelta(days=interval)
    return rule.created_at + timedelta(days=rule.interval_days)

def serialize(db, rule):
    p = db.get(Product, rule.product_id)
    return {"id": rule.id, "product_id": rule.product_id, "name": p.name_ka,
            "quantity": rule.quantity, "interval_days": rule.interval_days,
            "max_total": float(rule.max_total), "enabled": rule.enabled,
            "next_due": due_at(db, rule).isoformat() + "Z"}

def tick(db, family_id=None):
    if not (settings.demo_mode and settings.environment == "local" and settings.auto_shopping_enabled):
        return []
    if not LOCK.acquire(blocking=False):
        return []
    results = []
    try:
        q = select(AutoShoppingRule).where(AutoShoppingRule.enabled.is_(True))
        if family_id:
            q = q.where(AutoShoppingRule.family_id == family_id)
        for rule in db.scalars(q).all():
            now = utcnow()
            if due_at(db, rule) > now or (rule.last_attempt and rule.last_attempt > now - timedelta(days=1)):
                continue
            owner = db.scalar(select(FamilyMember).where(FamilyMember.family_id == rule.family_id,
                      FamilyMember.user_id == rule.owner_id, FamilyMember.role == "owner"))
            if not owner:
                continue
            pending = db.scalar(select(Order.id).join(OrderItem).where(Order.family_id == rule.family_id,
                      OrderItem.product_id == rule.product_id,
                      Order.status.in_(["draft", "awaiting_approval", "approved", "processing", "unknown", "authorized"])).limit(1))
            if pending:
                continue
            policy = get_policy(db, rule.family_id)
            if not policy.auto_execute:
                continue
            if settings.flitt_enabled:
                from ..payments.flitt import card_ready
                if not card_ready(rule.family_id):
                    continue
            state = budget_state(db, rule.family_id)
            cap = min(D(rule.max_total), D(policy.autonomous_limit), D(state["week_remaining"]), D(state["month_remaining"]))
            p = db.get(Product, rule.product_id)
            if cap <= 0 or not p or p.prescription_only or p.category not in policy.allowed_categories:
                continue
            claim = db.execute(update(AutoShoppingRule).where(AutoShoppingRule.id == rule.id,
                AutoShoppingRule.enabled.is_(True),
                AutoShoppingRule.last_attempt.is_(None) | (AutoShoppingRule.last_attempt <= now - timedelta(days=1)))
                .values(last_attempt=now))
            db.commit()
            if claim.rowcount != 1:
                continue
            intent = {"budget": float(cap), "needs": [{"product_id": p.id, "category": p.category,
                       "quantity": rule.quantity, "essential": True, "source": "request"}]}
            plan = optimize(db, family_id=rule.family_id, policy=policy,
                            prefs=get_preferences(db, rule.family_id), intent=intent)
            if not plan.get("ok") or not plan.get("items") or D(plan["total"]) > cap:
                continue
            if any(i["product_id"] != p.id for i in plan["items"]) or sum(i["quantity"] for i in plan["items"]) != rule.quantity:
                continue
            run = AgentRun(family_id=rule.family_id, user_id=rule.owner_id,
                    request_text="Scheduled family replenishment", planner="scheduled-history",
                    status="running", result={"intent": jsonable(intent), "auto_rule_id": rule.id})
            db.add(run)
            db.flush()
            fw = evaluate(db, family_id=rule.family_id, user_id=rule.owner_id, items=plan["items"],
                   merchant_ids=plan["merchant_ids"], items_total=plan["items_total"],
                   delivery_total=plan["delivery_total"], total=plan["total"], idempotency_key=run.id)
            if not fw["allowed"]:
                run.status = "blocked"
                db.commit()
                continue
            approval = fw["requires_approval"] or p.category in ("pharmacy", "baby")
            basket = save_basket(db, family_id=rule.family_id, plan=plan, run_id=run.id)
            order = build_order(db, family_id=rule.family_id, user_id=rule.owner_id, basket=basket,
                      run_id=run.id, explanation="ოჯახის ავტომატური შევსება", requires_approval=approval,
                      approval_reasons=fw["approval_reasons_ka"] + (["საჭიროა გადახდის დადასტურება."] if approval else []),
                      firewall_summary=jsonable(fw))
            run.basket_id, run.order_id = basket.id, order.id
            run.status = "awaiting_approval" if approval else "planned"
            db.commit()
            if not approval:
                execute_order(db, order, user_id=rule.owner_id)
            run.status = order.status
            run.finished_at = utcnow()
            db.commit()
            results.append({"order_id": order.id, "status": order.status})
        return results
    finally:
        LOCK.release()
