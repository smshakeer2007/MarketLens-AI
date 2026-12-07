"""
Phase 9 Versioned, Idempotent Database Migration Runner.

Replaces ad-hoc column checks with a `schema_version` table and ordered,
idempotent migrations that upgrade an existing Phase 0+ database in place.
"""
from __future__ import annotations

import datetime
import logging
from typing import Awaitable, Callable, List, Tuple

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

logger = logging.getLogger(__name__)


async def _get_sqlite_columns(conn: AsyncConnection, table: str) -> set[str]:
    res = await conn.execute(text(f"PRAGMA table_info({table})"))
    return {row[1] for row in res.fetchall()}


async def _add_column_if_missing(
    conn: AsyncConnection,
    dialect: str,
    table: str,
    col_name: str,
    col_def_sqlite: str,
    col_def_pg: str,
) -> None:
    if dialect == "sqlite":
        cols = await _get_sqlite_columns(conn, table)
        if cols and col_name not in cols:
            await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def_sqlite}"))
    else:
        await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col_name} {col_def_pg}"))


async def _m001_screener_earnings_quality(conn: AsyncConnection, dialect: str) -> None:
    await _add_column_if_missing(
        conn, dialect, "screener_snapshots",
        "earnings_quality_warning", "BOOLEAN NOT NULL DEFAULT 0", "BOOLEAN NOT NULL DEFAULT FALSE",
    )
    await _add_column_if_missing(
        conn, dialect, "screener_snapshots",
        "earnings_quality_note", "VARCHAR(512)", "VARCHAR(512)",
    )


async def _m002_screener_score_basis(conn: AsyncConnection, dialect: str) -> None:
    await _add_column_if_missing(
        conn, dialect, "screener_snapshots",
        "live_signal_score", "FLOAT", "DOUBLE PRECISION",
    )
    await _add_column_if_missing(
        conn, dialect, "screener_snapshots",
        "score_basis", "VARCHAR(24) NOT NULL DEFAULT 'completed'", "VARCHAR(24) NOT NULL DEFAULT 'completed'",
    )


async def _m003_news_sentiment_snapshot_index(conn: AsyncConnection, dialect: str) -> None:
    if dialect == "sqlite":
        await conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_news_sentiment_ticker_date "
                "ON news_sentiment_snapshots (ticker, snapshot_date)"
            )
        )
    else:
        await conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_news_sentiment_ticker_date "
                "ON news_sentiment_snapshots (ticker, snapshot_date)"
            )
        )


MIGRATIONS: List[Tuple[int, str, Callable[[AsyncConnection, str], Awaitable[None]]]] = [
    (1, "Add earnings_quality columns to screener_snapshots", _m001_screener_earnings_quality),
    (2, "Add score_basis and live_signal_score columns to screener_snapshots", _m002_screener_score_basis),
    (3, "Ensure composite index on news_sentiment_snapshots", _m003_news_sentiment_snapshot_index),
]


async def run_versioned_migrations(conn: AsyncConnection, dialect_name: str) -> int:
    """
    Create `schema_version` table if missing and apply any pending migrations in order.
    Returns the highest applied schema version.
    """
    await conn.execute(
        text(
            "CREATE TABLE IF NOT EXISTS schema_version ("
            "version INTEGER PRIMARY KEY, "
            "description VARCHAR(255) NOT NULL, "
            "applied_at VARCHAR(64) NOT NULL"
            ")"
        )
    )
    res = await conn.execute(text("SELECT version FROM schema_version"))
    applied = {int(r[0]) for r in res.fetchall()}

    now_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for ver, desc, fn in MIGRATIONS:
        if ver in applied:
            continue
        await fn(conn, dialect_name)
        await conn.execute(
            text("INSERT INTO schema_version (version, description, applied_at) VALUES (:v, :d, :ts)"),
            {"v": ver, "d": desc, "ts": now_iso},
        )
        logger.info("Applied DB migration v%d: %s", ver, desc)
        applied.add(ver)

    return max(applied) if applied else 0
