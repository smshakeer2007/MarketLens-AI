"""
Phase 9 Observability:
  - ContextVar request ID injected into every log record and returned as X-Request-ID
  - Optional structured JSON logging (`LOG_FORMAT=json`)
  - Secret redaction filter preventing accidental leakage of keys/tokens in logs
  - Redacted startup configuration logger
  - Git commit & app version helper for `/admin/status`
"""
from __future__ import annotations

import datetime
import json
import logging
import subprocess
from contextvars import ContextVar
from pathlib import Path
from typing import Optional

from backend.app.core.config import settings

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")


class RequestIdAndSecretFilter(logging.Filter):
    """Attaches `request_id` to every LogRecord and redacts known configured secrets."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get("-")
        secrets = [
            settings.APP_ACCESS_KEY,
            settings.GEMINI_API_KEY,
            settings.OPENAI_API_KEY,
            settings.TELEGRAM_BOT_TOKEN,
            settings.SMTP_PASSWORD,
        ]
        if isinstance(record.msg, str):
            msg = record.msg
            for sec in secrets:
                s = (sec or "").strip()
                if s and len(s) >= 4 and s in msg:
                    msg = msg.replace(s, "[REDACTED]")
            record.msg = msg
        return True


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", "-"),
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, separators=(",", ":"))


def configure_logging() -> None:
    root = logging.getLogger()
    level = getattr(logging, (settings.LOG_LEVEL or "INFO").upper(), logging.INFO)
    root.setLevel(level)

    if not root.handlers:
        handler = logging.StreamHandler()
        root.addHandler(handler)

    use_json = (settings.LOG_FORMAT or "text").strip().lower() == "json"
    fmt = (
        JsonLogFormatter()
        if use_json
        else logging.Formatter("%(asctime)s [%(levelname)s] [req=%(request_id)s] %(name)s: %(message)s")
    )
    filt = RequestIdAndSecretFilter()
    for handler in root.handlers:
        handler.setFormatter(fmt)
        # Avoid duplicate filters on repeated configure_logging calls
        handler.filters = [f for f in handler.filters if not isinstance(f, RequestIdAndSecretFilter)]
        handler.addFilter(filt)


def log_startup_config(logger: logging.Logger) -> None:
    def _status(val: str) -> str:
        return "configured" if (val or "").strip() else "unset"

    db_display = settings.DATABASE_URL.split("@")[-1] if "@" in settings.DATABASE_URL else settings.DATABASE_URL
    logger.info(
        "Startup config: env=%s version=%s log_format=%s db=%s cors_origins=%s "
        "access_key=%s gemini_key=%s telegram=%s scheduler=%s global_rl=%d/m expensive_rl=%d/m",
        settings.ENVIRONMENT,
        settings.APP_VERSION,
        settings.LOG_FORMAT,
        db_display,
        settings.get_effective_cors_origins(),
        _status(settings.APP_ACCESS_KEY),
        _status(settings.GEMINI_API_KEY),
        _status(settings.TELEGRAM_BOT_TOKEN),
        settings.ALERTS_SCHEDULER_ENABLED,
        settings.GLOBAL_RATE_LIMIT_PER_MINUTE,
        settings.EXPENSIVE_RATE_LIMIT_PER_MINUTE,
    )


_GIT_COMMIT_CACHE: Optional[str] = None


def get_git_commit_short() -> str:
    global _GIT_COMMIT_CACHE
    if _GIT_COMMIT_CACHE is not None:
        return _GIT_COMMIT_CACHE
    try:
        repo_root = Path(__file__).resolve().parents[3]
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(repo_root),
            stderr=subprocess.DEVNULL,
            timeout=2,
        )
        _GIT_COMMIT_CACHE = out.decode("utf-8").strip() or "unknown"
    except Exception:
        _GIT_COMMIT_CACHE = "unknown"
    return _GIT_COMMIT_CACHE
