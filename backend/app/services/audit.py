"""Append-only audit log with a SHA-256 hash chain.

Every allow / block / flag / approval / payment event is recorded here. The
agent has no code path that can delete or update audit rows; SQLite triggers
additionally reject UPDATE/DELETE.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import AuditLog, utcnow
from .common import jsonable


def _digest(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def last_entry(db: Session) -> AuditLog | None:
    return db.scalars(select(AuditLog).order_by(AuditLog.seq.desc()).limit(1)).first()


def log(
    db: Session,
    *,
    family_id: str | None,
    actor: str,
    actor_type: str,
    action: str,
    rule: str = "",
    result: str = "info",
    detail: dict[str, Any] | None = None,
) -> AuditLog:
    previous = last_entry(db)
    seq = (previous.seq + 1) if previous else 1
    prev_hash = previous.hash if previous else "GENESIS"
    created_at = utcnow()
    body = {
        "seq": seq,
        "family_id": family_id,
        "actor": actor,
        "actor_type": actor_type,
        "action": action,
        "rule": rule,
        "result": result,
        "detail": jsonable(detail or {}),
        "created_at": created_at.isoformat(),
        "prev_hash": prev_hash,
    }
    entry = AuditLog(
        seq=seq,
        family_id=family_id,
        actor=actor,
        actor_type=actor_type,
        action=action,
        rule=rule,
        result=result,
        detail=body["detail"],
        prev_hash=prev_hash,
        hash=_digest(body),
        created_at=created_at,
    )
    db.add(entry)
    db.flush()
    return entry


def verify_chain(db: Session) -> dict[str, Any]:
    rows = list(db.scalars(select(AuditLog).order_by(AuditLog.seq.asc())))
    prev = "GENESIS"
    broken: list[int] = []
    for row in rows:
        body = {
            "seq": row.seq,
            "family_id": row.family_id,
            "actor": row.actor,
            "actor_type": row.actor_type,
            "action": row.action,
            "rule": row.rule,
            "result": row.result,
            "detail": row.detail or {},
            "created_at": row.created_at.isoformat(),
            "prev_hash": row.prev_hash,
        }
        if row.prev_hash != prev or _digest(body) != row.hash:
            broken.append(row.seq)
        prev = row.hash
    return {
        "entries": len(rows),
        "valid": not broken,
        "first_broken_seq": broken[0] if broken else None,
        "broken_sequences": broken[:20],
        "checked_at": utcnow().isoformat(),
    }


def serialize(row: AuditLog) -> dict[str, Any]:
    return {
        "id": row.id,
        "seq": row.seq,
        "family_id": row.family_id,
        "actor": row.actor,
        "actor_type": row.actor_type,
        "action": row.action,
        "rule": row.rule,
        "result": row.result,
        "detail": row.detail or {},
        "prev_hash": row.prev_hash[:12],
        "hash": row.hash[:16],
        "created_at": row.created_at.isoformat() + "Z",
    }


def ensure_datetime(value: datetime | None) -> str | None:
    return value.isoformat() if value else None
