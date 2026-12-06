from sqlalchemy.orm import Session

from ..config import settings
from .base import PaymentProvider, ProviderNotConfigured
from .mock import MockPaymentProvider
from .tbc import TBCPaymentProvider


def get_provider(db: Session, name: str | None = None) -> PaymentProvider:
    provider = (name or "mock").lower()
    if provider == "flitt":
        from .flitt import FlittProvider
        if not settings.demo_mode or settings.environment != "local":
            raise ProviderNotConfigured("Flitt public test merchant is local demo only")
        return FlittProvider(db)
    if provider == "tbc":
        if not settings.tbc_configured:
            raise ProviderNotConfigured("TBC provider is not configured; using mock is required for the demo.")
        return TBCPaymentProvider(db)
    return MockPaymentProvider(db)


def provider_status() -> list[dict]:
    return [
        {"id": "flitt", "name": "Flitt Sandbox", "configured": settings.flitt_enabled, "real_money": False},
        {
            "id": "mock",
            "name": "Mock sandbox provider",
            "configured": True,
            "real_money": False,
            "description_ka": "სრულად მუშა სანდბოქსის პროვაიდერი. რეალური თანხა არ იხარჯება.",
        },
        {
            "id": "tbc",
            "name": "TBC E-Commerce (Checkout)",
            "configured": settings.tbc_configured,
            "real_money": False,
            "description_ka": "TBC Checkout-ის მხოლოდ დოკუმენტირებული endpoint-ები. გამორთულია სანდბოქსის credentials-ის გარეშე.",
            "docs": [
                "https://developers.tbcbank.ge/reference/post_v1-tpay-payments.md",
                "https://developers.tbcbank.ge/reference/get_v1-tpay-payments-payid.md",
            ],
        },
    ]
