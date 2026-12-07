import json
import os
from typing import List
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEFAULT_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "https://smshakeer2007.github.io",
]


class Settings(BaseSettings):
    PROJECT_NAME: str = "MarketLens AI"
    APP_VERSION: str = "1.0.0"
    API_V1_PREFIX: str = "/api/v1"
    ENVIRONMENT: str = os.getenv("ENVIRONMENT", "development")  # "development" | "production"
    DEBUG: bool = False

    # Logging / Observability
    LOG_FORMAT: str = os.getenv("LOG_FORMAT", "text")  # "text" | "json"
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")

    # CORS — comma-separated or JSON list; wildcard disallowed in production
    ALLOWED_ORIGINS: List[str] = list(_DEFAULT_ORIGINS)

    @field_validator("ALLOWED_ORIGINS", mode="before")
    @classmethod
    def parse_allowed_origins(cls, v):
        if isinstance(v, str):
            raw = v.strip()
            if not raw:
                return list(_DEFAULT_ORIGINS)
            if raw.startswith("["):
                return json.loads(raw)
            return [item.strip() for item in raw.split(",") if item.strip()]
        return v

    def get_effective_cors_origins(self) -> List[str]:
        origins = [o for o in self.ALLOWED_ORIGINS if o]
        if self.ENVIRONMENT.lower() == "production":
            origins = [o for o in origins if o != "*"]
        return origins

    # Database (env-driven; SQLite default)
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./marketlens.db")
    SYNC_DATABASE_URL: str = os.getenv("SYNC_DATABASE_URL", "sqlite:///./marketlens.db")

    # Cache settings
    CACHE_EXPIRATION_SECONDS: int = 300  # 5 minutes for live intraday data
    HISTORICAL_CACHE_EXPIRATION_SECONDS: int = 86400  # 24 hours for closed history

    # Screener snapshot settings
    SCREENER_MAX_AGE_HOURS: int = int(os.getenv("SCREENER_MAX_AGE_HOURS", "24"))
    SCREENER_CROSS_LOOKBACK_DAYS: int = int(os.getenv("SCREENER_CROSS_LOOKBACK_DAYS", "20"))

    # Optional shared access key for private/admin endpoints
    APP_ACCESS_KEY: str = os.getenv("APP_ACCESS_KEY", "")

    # Alerts Scheduler & Delivery Channels (all optional except in-app)
    ALERTS_SCHEDULER_ENABLED: bool = os.getenv("ALERTS_SCHEDULER_ENABLED", "true").lower() in ("1", "true", "yes")
    ALERTS_CHECK_INTERVAL_MINUTES: int = int(os.getenv("ALERTS_CHECK_INTERVAL_MINUTES", "15"))
    TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_CHAT_ID: str = os.getenv("TELEGRAM_CHAT_ID", "")
    SMTP_HOST: str = os.getenv("SMTP_HOST", "")
    SMTP_PORT: int = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER: str = os.getenv("SMTP_USER", "")
    SMTP_PASSWORD: str = os.getenv("SMTP_PASSWORD", "")
    SMTP_FROM: str = os.getenv("SMTP_FROM", "")
    ALERT_EMAIL_TO: str = os.getenv("ALERT_EMAIL_TO", "")

    # AI / LLM configuration (server-side only; NEVER exposed to frontend)
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "gemini")

    # Phase 8 Chat Abuse Controls
    CHAT_RATE_LIMIT_PER_MINUTE: int = int(os.getenv("CHAT_RATE_LIMIT_PER_MINUTE", "20"))
    CHAT_RATE_LIMIT_PER_DAY: int = int(os.getenv("CHAT_RATE_LIMIT_PER_DAY", "200"))
    CHAT_TIMEOUT_SECONDS: float = float(os.getenv("CHAT_TIMEOUT_SECONDS", "15.0"))
    CHAT_MAX_OUTPUT_CHARS: int = int(os.getenv("CHAT_MAX_OUTPUT_CHARS", "1400"))

    # Phase 9 Global & Expensive-Endpoint Rate Limiting + Request Caps
    TRUST_PROXY_HEADERS: bool = os.getenv("TRUST_PROXY_HEADERS", "false").lower() in ("1", "true", "yes")
    RATE_LIMIT_ENABLED: bool = os.getenv("RATE_LIMIT_ENABLED", "true").lower() in ("1", "true", "yes")
    GLOBAL_RATE_LIMIT_PER_MINUTE: int = int(os.getenv("GLOBAL_RATE_LIMIT_PER_MINUTE", "120"))
    EXPENSIVE_RATE_LIMIT_PER_MINUTE: int = int(os.getenv("EXPENSIVE_RATE_LIMIT_PER_MINUTE", "10"))
    RATE_LIMIT_PER_MINUTE: int = 60

    MAX_CSV_UPLOAD_BYTES: int = int(os.getenv("MAX_CSV_UPLOAD_BYTES", "2097152"))  # 2 MiB
    MAX_COMPARE_TICKERS: int = int(os.getenv("MAX_COMPARE_TICKERS", "8"))
    MAX_BASKET_TICKERS: int = int(os.getenv("MAX_BASKET_TICKERS", "50"))
    MAX_SCREENER_CUSTOM_TICKERS: int = int(os.getenv("MAX_SCREENER_CUSTOM_TICKERS", "100"))

    # Market Risk-Free Rates
    RISK_FREE_RATE_US: float = float(os.getenv("RISK_FREE_RATE_US", "0.045"))
    RISK_FREE_RATE_INDIA: float = float(os.getenv("RISK_FREE_RATE_INDIA", "0.0675"))

    def get_risk_free_rate(self, ticker: str) -> float:
        clean = ticker.strip().upper()
        if clean.endswith(".NS") or clean.endswith(".BO") or clean in ("^NSEI", "^BSESN", "NIFTY", "SENSEX"):
            return self.RISK_FREE_RATE_INDIA
        return self.RISK_FREE_RATE_US

    LEGAL_DISCLAIMER: str = (
        "MarketLens AI is an educational and analytical tool only, NOT financial advice. "
        "All calculations, trend signals, and forecasts are probabilistic models based on historical data "
        "and do not guarantee future returns. Always perform your own due diligence."
    )

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


settings = Settings()
