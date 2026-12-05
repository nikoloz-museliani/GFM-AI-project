"""Payment provider abstraction. Only documented TBC endpoints are implemented;
the mock provider is the default for the demo."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from ..models import Order, PaymentMandate


class PaymentError(Exception):
    code = "payment_error"


class ProviderNotConfigured(PaymentError):
    code = "provider_not_configured"


class ProviderTimeout(PaymentError):
    code = "provider_timeout"


class ProviderUnavailable(PaymentError):
    code = "provider_unavailable"


@dataclass
class PaymentResult:
    status: str  # succeeded | failed | unknown | processing
    provider_ref: str = ""
    provider_status: str = ""
    result_code: str = ""
    raw: dict[str, Any] = field(default_factory=dict)
    redirect_url: str | None = None
    is_sandbox: bool = True
    provider: str = "mock"


@dataclass
class RefundResult:
    status: str  # confirmed | failed | pending
    provider_ref: str = ""
    raw: dict[str, Any] = field(default_factory=dict)
    is_sandbox: bool = True


@dataclass
class InstallmentOffer:
    months: int
    monthly_amount: float
    total_amount: float
    annual_rate_pct: float
    provider: str
    is_sandbox: bool = True
    note: str = "Proposed sandbox offer. Never activated without explicit consent."


class PaymentProvider(ABC):
    name = "abstract"

    def __init__(self, db: Session):
        self.db = db

    @abstractmethod
    def pay(self, order: Order, mandate: PaymentMandate, provider_ref: str) -> PaymentResult:
        ...

    @abstractmethod
    def get_status(self, provider_ref: str) -> PaymentResult:
        ...

    @abstractmethod
    def refund(self, provider_ref: str, amount: float, reason: str) -> RefundResult:
        ...

    def installment_offers(self, amount: float) -> list[InstallmentOffer]:
        return []

    def split_payment(self, amount: float) -> dict[str, Any] | None:
        """A split payment is an immediate division of the amount between payers.
        It is NOT an installment/financing product. Sandbox only."""
        return None
