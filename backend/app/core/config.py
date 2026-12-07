from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import List
import os

class Settings(BaseSettings):
    PROJECT_NAME: str = "MarketLens AI"
    API_V1_PREFIX: str = "/api/v1"
    DEBUG: bool = False
    
    # CORS
    ALLOWED_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "*"
    ]
    
    # Database
    DATABASE_URL: str = "sqlite+aiosqlite:///./marketlens.db"
    SYNC_DATABASE_URL: str = "sqlite:///./marketlens.db"
    
    # Cache settings
    CACHE_EXPIRATION_SECONDS: int = 300  # 5 minutes for live intraday data
    HISTORICAL_CACHE_EXPIRATION_SECONDS: int = 86400  # 24 hours for closed history

    # Screener snapshot settings
    SCREENER_MAX_AGE_HOURS: int = int(os.getenv("SCREENER_MAX_AGE_HOURS", "24"))
    SCREENER_CROSS_LOOKBACK_DAYS: int = int(os.getenv("SCREENER_CROSS_LOOKBACK_DAYS", "20"))

    # Optional shared access key for private endpoints (/alerts, /portfolio)
    # When empty/unset, endpoints remain open for local development. Never log this value.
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
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "gemini")  # "gemini", "openai", or "offline"

    # Phase 8 Chat Abuse Controls
    CHAT_RATE_LIMIT_PER_MINUTE: int = int(os.getenv("CHAT_RATE_LIMIT_PER_MINUTE", "20"))
    CHAT_RATE_LIMIT_PER_DAY: int = int(os.getenv("CHAT_RATE_LIMIT_PER_DAY", "200"))
    CHAT_TIMEOUT_SECONDS: float = float(os.getenv("CHAT_TIMEOUT_SECONDS", "15.0"))
    CHAT_MAX_OUTPUT_CHARS: int = int(os.getenv("CHAT_MAX_OUTPUT_CHARS", "1400"))
    
    # Rate Limiting
    RATE_LIMIT_PER_MINUTE: int = 60
    
    # Market Risk-Free Rates (Annualized decimals, overridable via env vars)
    # Default US 10Y Treasury ~4.5%, India 10Y G-Sec ~6.75%
    RISK_FREE_RATE_US: float = float(os.getenv("RISK_FREE_RATE_US", "0.045"))
    RISK_FREE_RATE_INDIA: float = float(os.getenv("RISK_FREE_RATE_INDIA", "0.0675"))

    def get_risk_free_rate(self, ticker: str) -> float:
        """Returns the market-appropriate annualized risk-free rate for the ticker."""
        clean = ticker.strip().upper()
        if clean.endswith(".NS") or clean.endswith(".BO") or clean in ("^NSEI", "^BSESN", "NIFTY", "SENSEX"):
            return self.RISK_FREE_RATE_INDIA
        return self.RISK_FREE_RATE_US

    # Mandatory Disclaimer
    LEGAL_DISCLAIMER: str = (
        "MarketLens AI is an educational and analytical tool only, NOT financial advice. "
        "All calculations, trend signals, and forecasts are probabilistic models based on historical data "
        "and do not guarantee future returns. Always perform your own due diligence."
    )

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

settings = Settings()

