from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import declarative_base
from backend.app.core.config import settings

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DEBUG,
    connect_args={"check_same_thread": False}
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False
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

async def init_db():
    # Ensure all ORM models are registered on Base.metadata before create_all
    import backend.app.db.models  # noqa: F401
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Lightweight additive migration for existing SQLite databases
        if "sqlite" in settings.DATABASE_URL:
            res = await conn.execute(text("PRAGMA table_info(screener_snapshots)"))
            existing_cols = {row[1] for row in res.fetchall()}
            if existing_cols:
                if "earnings_quality_warning" not in existing_cols:
                    await conn.execute(
                        text("ALTER TABLE screener_snapshots ADD COLUMN earnings_quality_warning BOOLEAN NOT NULL DEFAULT 0")
                    )
                if "earnings_quality_note" not in existing_cols:
                    await conn.execute(
                        text("ALTER TABLE screener_snapshots ADD COLUMN earnings_quality_note VARCHAR(512)")
                    )

