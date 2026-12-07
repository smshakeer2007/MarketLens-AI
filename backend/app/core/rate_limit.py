"""
Phase 9 Global & Expensive-Endpoint Per-IP Rate Limiter.

In-memory sliding-window rate limiter supporting:
  - Skipping liveness/readiness probes (`/health`, `/health/ready`)
  - Stricter per-minute caps on expensive compute/LLM/PDF/refresh endpoints
  - Global per-minute cap across all other API endpoints
  - HTTP 429 JSON responses with standard `Retry-After` header
"""
from __future__ import annotations

import re
import time
from collections import deque
from typing import Deque, Dict, Optional, Tuple

from fastapi import Request

from backend.app.core.config import settings


def resolve_client_ip(request: Request) -> str:
    """
    Resolve client IP safely:
      - When TRUST_PROXY_HEADERS=true (behind Render / reverse proxy), use the left-most
        entry in X-Forwarded-For.
      - Otherwise (default for local dev), ignore X-Forwarded-For to prevent header spoofing
        and use request.client.host.
    """
    if settings.TRUST_PROXY_HEADERS:
        fwd = request.headers.get("x-forwarded-for")
        if fwd:
            leftmost = fwd.split(",")[0].strip()
            if leftmost:
                return leftmost
    if request.client and request.client.host:
        return request.client.host
    return "127.0.0.1"

EXPENSIVE_PATTERNS = [
    re.compile(r"/screener/refresh$"),
    re.compile(r"/backtest/(sweep|walk-forward|monte-carlo|basket)$"),
    re.compile(r"/portfolio/optimize$"),
    re.compile(r"/stocks/[^/]+/(chat|report\.pdf|facts)$"),
]

SKIP_PATHS = {"/health", "/health/ready", "/"}


def is_expensive_path(path: str) -> bool:
    return any(p.search(path) for p in EXPENSIVE_PATTERNS)


class GlobalEndpointRateLimiter:
    def __init__(self) -> None:
        self._global_hits: Dict[str, Deque[float]] = {}
        self._expensive_hits: Dict[str, Deque[float]] = {}

    def reset(self) -> None:
        self._global_hits.clear()
        self._expensive_hits.clear()

    def check(
        self,
        client_ip: str,
        path: str,
        now_ts: Optional[float] = None,
        global_limit: Optional[int] = None,
        expensive_limit: Optional[int] = None,
    ) -> Tuple[bool, int, str]:
        """
        Returns `(allowed, retry_after_seconds, reason)`.
        """
        if not settings.RATE_LIMIT_ENABLED:
            return True, 0, ""
        if path in SKIP_PATHS:
            return True, 0, ""

        now = now_ts if now_ts is not None else time.time()
        ip = (client_ip or "unknown").strip()

        g_lim = global_limit if global_limit is not None else settings.GLOBAL_RATE_LIMIT_PER_MINUTE
        e_lim = expensive_limit if expensive_limit is not None else settings.EXPENSIVE_RATE_LIMIT_PER_MINUTE

        if is_expensive_path(path):
            eq = self._expensive_hits.setdefault(f"{ip}:exp", deque())
            while eq and now - eq[0] >= 60.0:
                eq.popleft()
            if len(eq) >= e_lim:
                retry = max(1, int(60.0 - (now - eq[0])) + 1)
                return False, retry, f"Rate limit exceeded for expensive endpoint ({e_lim}/min). Retry in {retry}s."
            eq.append(now)

        gq = self._global_hits.setdefault(ip, deque())
        while gq and now - gq[0] >= 60.0:
            gq.popleft()
        if len(gq) >= g_lim:
            retry = max(1, int(60.0 - (now - gq[0])) + 1)
            return False, retry, f"Global API rate limit exceeded ({g_lim}/min). Retry in {retry}s."
        gq.append(now)

        return True, 0, ""


global_rate_limiter = GlobalEndpointRateLimiter()
