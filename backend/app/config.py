from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    """All configuration comes from environment / .env. Nothing secret is hardcoded
    for production; the defaults below are clearly-labelled local sandbox values."""

    model_config = SettingsConfigDict(
        env_file=(str(REPO_DIR / ".env"), str(BACKEND_DIR / ".env"), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "FAMILY AI"
    environment: str = "local"
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'family_ai.db').as_posix()}"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Demo auth: the frontend sends X-User-Id. Not production authentication.
    demo_mode: bool = True
    default_user_email: str = "nino@family.ge"

    flitt_enabled: bool = False
    auto_shopping_enabled: bool = False

    # Payment sandbox secrets (mock provider only)
    mock_webhook_secret: str = "local-mock-webhook-secret-change-me"
    executor_token: str = "local-executor-token-change-me"
    payment_callback_url: str = "http://localhost:8000/api/webhooks/payments/mock"

    # LLM (OpenAI-compatible chat completions + tool calling).
    llm_provider: str = ""
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout_seconds: int = 60
    vision_model: str = ""

    # TBC E-Commerce (Checkout). Only the documented endpoints are implemented.
    tbc_enabled: bool = False
    tbc_api_base_url: str = ""  # docs: production https://api.tbcbank.ge ; sandbox URL must be taken from the merchant onboarding docs
    tbc_apikey: str = ""
    tbc_client_id: str = ""
    tbc_client_secret: str = ""
    tbc_return_url: str = "http://localhost:3000/orders"
    tbc_timeout_seconds: int = 30

    # Merchant MCP server transport. "stdio" spawns app.mcp.server as a child process.
    mcp_transport: str = "stdio"
    mcp_timeout_seconds: int = 45

    # Business rules that are configurable but never adjustable by the agent.
    currency: str = "GEL"
    pharmacy_autonomous_limit: float = 0.0  # pharmacy ALWAYS requires human approval

    @property
    def llm_configured(self) -> bool:
        return bool(self.llm_base_url and self.llm_api_key and self.llm_model)

    @property
    def tbc_configured(self) -> bool:
        return bool(
            self.tbc_enabled
            and self.environment.lower() != "production"
            and self.tbc_api_base_url.rstrip("/") == "https://test-api.tbcbank.ge"
            and self.tbc_apikey
            and self.tbc_client_id
            and self.tbc_client_secret
        )

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
