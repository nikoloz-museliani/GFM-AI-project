"""Georgian request understanding.

This parser is deliberately deterministic and dependency-free. It is the
fallback planner's understanding layer and it also validates/normalises whatever
an LLM proposes (the LLM never gets to invent prices or limits).
"""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import FamilyPolicy, Product, RecurringPurchase, utcnow
from .common import days_from_now

BUDGET_RE = re.compile(r"(\d[\d\s.,]*)\s*(ლარ|ლარი|₾|gel|lari)", re.IGNORECASE)

# Georgian keyword -> product id (deterministic demo mapping)
KEYWORD_PRODUCTS: dict[str, str] = {
    "milk": "prd_002",
    "bread": "prd_016",
    "egg": "prd_024",
    "banana": "prd_035",
    "apple": "prd_036",
    "yogurt": "prd_009",
    "croissant": "prd_021",
    "კრუასან": "prd_021",
    "რძე": "prd_002",
    "რძის": "prd_002",
    "პურ": "prd_016",
    "კვერცხ": "prd_024",
    "ქათამ": "prd_026",
    "ხორც": "prd_028",
    "ყველ": "prd_005",
    "იოგურტ": "prd_009",
    "კარაქ": "prd_011",
    "მაწონ": "prd_008",
    "ბანან": "prd_035",
    "ვაშლ": "prd_036",
    "პომიდორ": "prd_041",
    "კიტრ": "prd_040",
    "კარტოფილ": "prd_042",
    "ხახვ": "prd_043",
    "სტაფილ": "prd_044",
    "ლიმონ": "prd_047",
    "შაქარ": "prd_051",
    "ბრინჯ": "prd_053",
    "მაკარონ": "prd_054",
    "ფქვილ": "prd_055",
    "ზეთ": "prd_056",
    "ჩაი": "prd_068",
    "ყავა": "prd_069",
    "წვენ": "prd_072",
    "წყალ": "prd_066",
    "საფენ": "prd_087",
    "პემპერს": "prd_087",
    "შამპუნ": "prd_081",
    "კბილის": "prd_083",
    "საპონ": "prd_082",
    "სარეცხ": "prd_077",
    "ტუალეტის": "prd_079",
    "ქაღალდ": "prd_079",
    "პარაცეტამოლ": "prd_092",
    "იბუპროფენ": "prd_093",
    "ვიტამინ": "prd_094",
    "ბინტ": "prd_096",
    "ნარევ": "prd_088",
    "ბავშვის კვება": "prd_091",
}


def parse_budget(text: str) -> float | None:
    match = BUDGET_RE.search(text)
    if not match:
        return None
    raw = match.group(1).replace(" ", "").replace(",", ".")
    try:
        value = float(raw)
    except ValueError:
        return None
    if 0 <= value <= 100000:
        return round(value, 2)
    return None


def _requested_product_ids(text: str) -> list[tuple[str, str]]:
    lowered = text.lower()
    found: list[tuple[str, str]] = []
    seen: set[str] = set()
    for keyword, product_id in KEYWORD_PRODUCTS.items():
        if (re.search(r"\b" + re.escape(keyword) + r"s?\b", lowered) if keyword.isascii() else keyword in lowered) and product_id not in seen:
            seen.add(product_id)
            found.append((product_id, keyword))
    return found


def parse_intent(db: Session, family_id: str, text: str, policy: FamilyPolicy) -> dict[str, Any]:
    lowered = text.lower()
    budget = parse_budget(text)
    monthly = any(token in lowered for token in ("თვიურ", "თვეში", "ერთი თვის", "monthly", "one month"))
    weekly = any(token in lowered for token in ("კვირ", "weekly", "one week"))
    if budget is None:
        if monthly:
            budget = float(policy.monthly_budget)
        elif weekly:
            budget = float(policy.weekly_budget)

    explicit = _requested_product_ids(text)
    needs: list[dict[str, Any]] = []
    seen: set[str] = set()

    for product_id, keyword in explicit:
        product = db.get(Product, product_id)
        if not product:
            continue
        needs.append(
            {
                "product_id": product_id,
                "quantity": 1,
                "essential": product.recurring_candidate,
                "category": product.category,
                "reason_ka": f"მოთხოვნაში ნახსენებია: „{keyword}“",
                "source": "request",
            }
        )
        seen.add(product_id)

    wants_weekly = weekly or any(
        token in lowered for token in ("პროდუქტები", "საკვები", "შესყიდვ", "ისტორი", "ჩვეულ")
    )
    snack = any(t in lowered for t in ("სასუსნავ", "წასახემს", "ტკბილეულ", "snack", "treat"))
    breakfast = any(t in lowered for t in ("საუზმ", "breakfast"))
    if (snack or breakfast) and not explicit:
        ids = ["prd_021", "prd_035", "prd_036", "prd_009"] if snack else ["prd_016", "prd_024", "prd_002", "prd_035"]
        for pid in ids:
            product = db.get(Product, pid)
            if product:
                needs.append({"product_id": pid, "quantity": 1, "essential": False,
                              "category": product.category, "reason_ka": "მოთხოვნის შესაბამისი პროდუქტი",
                              "source": "category_request"})
                seen.add(pid)
    wants_weekly = wants_weekly or any(t in lowered for t in ("groceries", "weekly shopping", "daily products", "ყოველდღიურ"))
    wants_weekly = wants_weekly and not snack and not breakfast
    if wants_weekly:
        rows = db.execute(
            select(RecurringPurchase, Product)
            .join(Product, Product.id == RecurringPurchase.product_id)
            .where(RecurringPurchase.family_id == family_id)
            .order_by(RecurringPurchase.next_expected_at)
        ).all()
        horizon = days_from_now(4)
        now = utcnow()
        for rec, product in rows:
            if product.id in seen:
                continue
            if product.category == "alcohol":
                continue
            due = rec.next_expected_at is None or rec.next_expected_at <= horizon
            if not due and not wants_weekly:
                continue
            if not rec.last_purchased_at or rec.last_purchased_at > now:
                continue
            quantity = max(1, min(4, round(rec.avg_quantity)))
            if product.category == "dairy" and product.size_label == "2.5 ლ":
                quantity = 1
            needs.append(
                {
                    "product_id": product.id,
                    "quantity": quantity,
                    "essential": rec.avg_interval_days <= 7,
                    "category": product.category,
                    "reason_ka": f"სავარაუდო შევსება: ყიდულობთ ~{rec.avg_interval_days:g} დღეში ერთხელ",
                    "source": "history",
                }
            )
            seen.add(product.id)

    # Always keep a small core of essentials when history is thin.
    core = ["prd_002", "prd_016", "prd_024"]
    for pid in core if wants_weekly else []:
        if pid not in seen:
            product = db.get(Product, pid)
            if product:
                needs.append(
                    {
                        "product_id": pid,
                        "quantity": 1,
                        "essential": True,
                        "category": product.category,
                        "reason_ka": "ძირითადი პროდუქტი",
                        "source": "baseline",
                    }
                )
                seen.add(pid)

    one_merchant = any(token in lowered for token in ("ერთ მაღაზიაში", "ერთი მაღაზი", "single merchant"))
    multi_merchant = any(token in lowered for token in ("რამდენიმე მაღაზი", "მრავალ"))
    excluded_categories = []
    if "ალკოჰოლ" in lowered:
        excluded_categories.append("alcohol")

    return {
        "raw_text": text,
        "focused_request": not wants_weekly,
        "category_request": snack or breakfast,
        "budget": budget,
        "period": "month" if monthly else "week",
        "needs": needs,
        "explicit_item_count": len(explicit),
        "one_merchant_only": one_merchant,
        "force_multi_merchant": multi_merchant and not one_merchant,
        "excluded_categories": excluded_categories,
        "prefer_lowest_price": any(token in lowered for token in ("საუკეთესო ფას", "იაფ", "შედარ")),
        "pharmacy_requested": any(n["category"] == "pharmacy" for n in needs),
        "notes_ka": "ოჯახის რეჟიმი: " + ("თვიური" if monthly else "კვირეული"),
        "is_estimate": True,
        "estimate_note_ka": "პროდუქტების რაოდენობა ისტორიიდან შეფასებულია და არა რეალური მარაგიდან.",
    }
