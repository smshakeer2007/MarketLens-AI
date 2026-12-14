import os
from typing import Any, Dict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import declarative_base

from backend.app.core.config import settings
from backend.app.db.migrations import run_versioned_migrations

_is_sqlite = "sqlite" in settings.DATABASE_URL.lower()
_connect_args = {"check_same_thread": False, "timeout": 15} if _is_sqlite else {}

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DEBUG,
    connect_args=_connect_args,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)

Base = declarative_base()


async def get_db():
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def init_db() -> int:
    # Ensure all ORM models are registered on Base.metadata before create_all
    import backend.app.db.models  # noqa: F401
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        dialect = conn.dialect.name
        if dialect == "sqlite":
            await conn.execute(text("PRAGMA journal_mode=WAL"))
            await conn.execute(text("PRAGMA synchronous=NORMAL"))
        return await run_versioned_migrations(conn, dialect)


async def check_db_ready() -> bool:
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


async def get_db_stats() -> Dict[str, Any]:
    tables = [
        "watchlist_items",
        "cached_price_data",
        "screener_snapshots",
        "alerts",
        "alert_events",
        "portfolio_holdings",
        "portfolio_transactions",
        "news_sentiment_snapshots",
    ]
    row_counts: Dict[str, int] = {}
    schema_ver = 0
    try:
        async with AsyncSessionLocal() as session:
            for tbl in tables:
                try:
                    res = await session.execute(text(f"SELECT COUNT(*) FROM {tbl}"))
                    row_counts[tbl] = int(res.scalar() or 0)
                except Exception:
                    row_counts[tbl] = -1
            try:
                res_v = await session.execute(text("SELECT MAX(version) FROM schema_version"))
                schema_ver = int(res_v.scalar() or 0)
            except Exception:
                schema_ver = 0
    except Exception:
        pass

    db_size_bytes: int | None = None
    database_path: str = settings.DATABASE_URL
    ephemeral_storage_warning: bool = False
    storage_note: str = "External or mounted database configured."

    if _is_sqlite and ":///" in settings.DATABASE_URL:
        path_part = settings.DATABASE_URL.split(":///", 1)[1].split("?", 1)[0]
        if path_part and path_part != ":memory:":
            abs_path = os.path.abspath(path_part)
            database_path = abs_path
            if os.path.exists(abs_path):
                db_size_bytes = os.path.getsize(abs_path)
            cwd_abs = os.path.abspath(os.getcwd())
            in_app_dir = abs_path.startswith(cwd_abs)
            in_tmp = abs_path.startswith("/tmp") or "\\temp\\" in abs_path.lower()
            is_render_ephemeral = bool(os.getenv("RENDER")) and not abs_path.startswith(("/var/data", "/data"))
            if in_app_dir or in_tmp or is_render_ephemeral:
                ephemeral_storage_warning = True
                storage_note = (
                    "SQLite file sits in local/ephemeral app storage and will be wiped on container redeploy "
                    "(mount a persistent disk e.g. /var/data/marketlens.db or use regular JSON backup exports)."
                )
            else:
                storage_note = f"SQLite file at {abs_path}"
        elif path_part == ":memory:":
            database_path = ":memory:"
            ephemeral_storage_warning = True
            storage_note = "In-memory SQLite database (non-persistent)."
    elif not _is_sqlite:
        database_path = settings.DATABASE_URL.split("@")[-1] if "@" in settings.DATABASE_URL else settings.DATABASE_URL

    return {
        "dialect": "sqlite" if _is_sqlite else settings.DATABASE_URL.split(":", 1)[0],
        "schema_version": schema_ver,
        "database_path": database_path,
        "ephemeral_storage_warning": ephemeral_storage_warning,
        "storage_note": storage_note,
        "db_size_bytes": db_size_bytes,
        "row_counts": row_counts,
    }
