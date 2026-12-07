"""
Optional shared access-key guard for single-user private endpoints (/alerts, /portfolio).

- When APP_ACCESS_KEY is unset/empty, requests pass through (local dev convenience).
- When APP_ACCESS_KEY is set, requests must supply a matching X-Access-Key header
  verified using constant-time comparison (hmac.compare_digest).
- The key value is never logged.
"""
from __future__ import annotations

import hmac
from typing import Optional

from fastapi import Header, HTTPException

from backend.app.core.config import settings


async def require_access_key(
    x_access_key: Optional[str] = Header(default=None, alias="X-Access-Key"),
) -> None:
    expected = (settings.APP_ACCESS_KEY or "").strip()
    if not expected:
        return

    provided = (x_access_key or "").strip()
    if not provided or not hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(
            status_code=401,
            detail="Access key required or invalid.",
            headers={"WWW-Authenticate": "X-Access-Key"},
        )
