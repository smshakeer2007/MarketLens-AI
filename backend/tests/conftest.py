import pytest
import pytest_asyncio
from backend.app.db.database import init_db

@pytest_asyncio.fixture(autouse=True, scope="function")
async def setup_database():
    await init_db()
