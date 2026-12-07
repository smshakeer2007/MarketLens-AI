"""
Peer selection service.

Loads the curated peer_map.json and returns relevant peers for a given
ticker, sector, and industry.  Falls back to sector-level defaults when
no industry-exact match exists.  Returns an empty list (never guesses)
when neither match is found.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import List, Optional

logger = logging.getLogger(__name__)

_PEER_MAP_PATH = Path(__file__).parent.parent / "data" / "peer_map.json"


def _load_peer_map() -> dict:
    try:
        with open(_PEER_MAP_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception as exc:  # pragma: no cover
        logger.error("Failed to load peer_map.json: %s", exc)
        return {}


# Module-level singleton (loaded once at import time)
_PEER_MAP: dict = _load_peer_map()


def _norm_key(text: str) -> str:
    """Normalize dashes and whitespace for flexible sector::industry matching."""
    return (
        text.replace("\u2014", "-")
        .replace("\u2013", "-")
        .replace(" - ", "-")
        .strip()
        .lower()
    )


def get_peers(
    ticker: str,
    sector: Optional[str],
    industry: Optional[str],
    max_peers: int = 8,
) -> List[str]:
    """
    Return a curated peer list for the given ticker.

    Lookup order:
      1. ``"sector::industry (India)"`` first for .NS/.BO tickers
      2. ``"sector::industry"`` exact or dash-normalized key
      3. Direct curated-group membership if ticker itself is listed under the same sector
      4. Market-appropriate sector fallback (``_fallback_by_sector_india`` or ``_fallback_by_sector``)
      5. Empty list → UI shows "No curated peers available"

    The requesting ticker is always removed from the returned list.
    """
    if not _PEER_MAP:
        return []

    ticker_upper = ticker.upper()
    is_indian = ticker_upper.endswith((".NS", ".BO"))
    fallbacks: dict = _PEER_MAP.get("_fallback_by_sector", {})
    india_fallbacks: dict = _PEER_MAP.get("_fallback_by_sector_india", {})
    candidates: List[str] = []

    # Build normalized lookup for non-metadata keys
    norm_index = {
        _norm_key(k): v
        for k, v in _PEER_MAP.items()
        if not k.startswith("_") and isinstance(v, dict)
    }

    if sector and industry:
        # 1. For Indian tickers, try India-qualified key first
        if is_indian:
            india_key = _norm_key(f"{sector}::{industry} (India)")
            if india_key in norm_index:
                candidates = list(norm_index[india_key].get("peers", []))

        # 2. Exact / dash-normalized sector::industry key
        if not candidates:
            key = _norm_key(f"{sector}::{industry}")
            if key in norm_index:
                candidates = list(norm_index[key].get("peers", []))

    # 3. Direct ticker membership inside a curated group (when sector matches)
    if not candidates and sector:
        sector_prefix = _norm_key(sector) + "::"
        for norm_k, entry in norm_index.items():
            if norm_k.startswith(sector_prefix):
                group_peers = entry.get("peers", [])
                if ticker_upper in [p.upper() for p in group_peers]:
                    candidates = list(group_peers)
                    break

    # 4. Sector fallback (market-aware for Indian tickers)
    if not candidates and sector:
        if is_indian and sector in india_fallbacks:
            candidates = list(india_fallbacks[sector])
        elif sector in fallbacks:
            candidates = list(fallbacks[sector])

    # Remove the querying ticker itself
    candidates = [p for p in candidates if p.upper() != ticker_upper]

    return candidates[:max_peers]


def add_custom_peer(ticker: str, peer: str) -> None:
    """
    Runtime-only: add a custom peer (not persisted to disk).
    Used by the compare endpoint when the user manually adds a ticker.
    """
    # No-op in the service layer; the frontend manages custom peer state.
    pass
