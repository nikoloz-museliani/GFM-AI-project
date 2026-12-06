from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class AgentRequest(BaseModel):
    message: str = Field(min_length=2, max_length=2000)
    demo_cash: float | None = Field(default=None, ge=0, le=100000)


class ApprovalRequest(BaseModel):
    expected_total: float | None = None
    basket_id: str | None = None
    note: str = ""


class RejectionRequest(BaseModel):
    note: str = ""


class PaymentRequest(BaseModel):
    provider: str = "mock"


class RefundRequest(BaseModel):
    amount: float | None = Field(default=None, ge=0.01, le=100000)
    reason: str = Field(default="მომხმარებლის მოთხოვნა", max_length=200)


class IssueReport(BaseModel):
    kind: str
    description: str = Field(default="", max_length=2000)
    affected_item: str | None = None
    evidence: dict[str, Any] = Field(default_factory=dict)


class PolicyUpdate(BaseModel):
    policy: dict[str, Any] = Field(default_factory=dict)
    preferences: dict[str, Any] = Field(default_factory=dict)


class DemoFlagUpdate(BaseModel):
    enabled: bool


class InjectionTest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class MoneyRequestCreate(BaseModel):
    amount: float = Field(gt=0, le=100000)
    reason: str = Field(min_length=2, max_length=500)
    to_member_id: str


class MoneyRequestResolve(BaseModel):
    action: str  # approve | decline
    note: str = ""


class CallbackPayload(BaseModel):
    event_id: str
    provider: str = "mock"
    transaction_ref: str
    status: str
    amount: float
    currency: str = "GEL"
