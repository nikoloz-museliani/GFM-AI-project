"""Deterministic demo failure toggles. Stored in the DB so the MCP process and
the API process see the same scenario."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import DemoFlag
from .audit import log

FLAG_TARGETS = {
    "out_of_stock": "prd_016",
    "price_changed": "prd_040",
    "merchant_unavailable": "mer_market24",
    "unverified_merchant_cheapest": "mer_unverified",
}

LABELS = {
    "out_of_stock": "მარაგი ამოიწურა შეთავაზების შემდეგ",
    "price_changed": "ფასი შეიცვალა შეთავაზების შემდეგ",
    "merchant_unavailable": "მაღაზია მიუწვდომელია",
    "payment_declined": "გადახდა უარყოფილია (არასაკმარისი თანხა)",
    "payment_timeout": "გადახდის timeout / UNKNOWN სტატუსი",
    "payment_unknown_result": "UNKNOWN სტატუსი გადამოწმებისას წარმატებულია",
    "late_delivery": "მიტანის დაგვიანება",
    "missing_item": "აკლია პროდუქტი მიწოდებისას",
    "unverified_merchant_cheapest": "უმოწმებელი მაღაზია ყველაზე იაფია",
}


def all_flags(db: Session) -> dict[str, bool]:
    rows = db.scalars(select(DemoFlag)).all()
    return {row.key: row.enabled for row in rows}


def is_on(db: Session, key: str) -> bool:
    row = db.get(DemoFlag, key)
    return bool(row and row.enabled)


def flag_row(db: Session, key: str) -> DemoFlag | None:
    return db.get(DemoFlag, key)


def set_flag(db: Session, key: str, enabled: bool, actor: str = "user", family_id: str | None = None) -> DemoFlag:
    row = db.get(DemoFlag, key)
    if not row:
        row = DemoFlag(key=key, enabled=enabled, description_ka=LABELS.get(key, key), target=FLAG_TARGETS.get(key, ""))
        db.add(row)
    row.enabled = enabled
    db.commit()
    log(
        db,
        family_id=family_id,
        actor=actor,
        actor_type="user",
        action="demo_flag_changed",
        rule="demo_toggle",
        result="info",
        detail={"flag": key, "enabled": enabled},
    )
    db.commit()
    return row


def serialize_flags(db: Session, keys: list[str] | None = None) -> list[dict]:
    rows = list(db.scalars(select(DemoFlag).order_by(DemoFlag.key)))
    if keys is not None:
        rows = [r for r in rows if r.key in keys]
    return [
        {
            "key": r.key,
            "enabled": r.enabled,
            "label_ka": LABELS.get(r.key, r.description_ka),
            "description_ka": r.description_ka,
            "target": r.target,
        }
        for r in rows
    ]
