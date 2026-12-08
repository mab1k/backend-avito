from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import asyncpg

from settings import settings


@asynccontextmanager
async def get_pg_connection() -> AsyncIterator[asyncpg.Connection]:
    connection = await asyncpg.connect(dsn=settings.database_dsn)
    try:
        yield connection
    finally:
        await connection.close()
