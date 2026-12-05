"""Shared helpers: money math, safe JSON, timestamps, API errors."""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from fastapi import HTTPException

from ..models import utcnow

CENT = Decimal("0.01")


def D(value: Any) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if value is None:
        return Decimal("0")
    return Decimal(str(value))


def money(value: Any) -> Decimal:
    return D(value).quantize(CENT, rounding=ROUND_HALF_UP)


def f(value: Any) -> float:
    return float(money(value))


def pct(part: Any, whole: Any) -> float:
    whole_d = D(whole)
    if whole_d == 0:
        return 0.0
    return round(float(D(part) / whole_d * 100), 1)


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat() + "Z" if dt else None


def days_ago(days: float) -> datetime:
    return utcnow() - timedelta(days=days)


def days_from_now(days: float) -> datetime:
    return utcnow() + timedelta(days=days)


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def fail(status_code: int, code: str, message_ka: str, **extra: Any) -> None:
    raise HTTPException(status_code=status_code, detail={"code": code, "message_ka": message_ka, **extra})


def jsonable(value: Any) -> Any:
    """Recursively convert Decimal/datetime for JSON columns and responses."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return iso(value)
    if isinstance(value, dict):
        return {k: jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(v) for v in value]
    return value
