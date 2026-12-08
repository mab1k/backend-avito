import asyncio
import logging
import sys

from clients.postgres import get_pg_connection

ADVISORY_LOCK_KEY = 4_201_337

logger = logging.getLogger("outbox_cleanup")


async def cleanup(connection) -> dict[str, int]:
    outbox_deleted = await connection.fetchval(
        """
        WITH deleted AS (
            DELETE FROM outbox
            WHERE published_at IS NOT NULL
              AND published_at < now() - interval '1 day'
            RETURNING 1
        )
        SELECT COUNT(*)::INT FROM deleted
        """
    )
    processed_deleted = await connection.fetchval(
        """
        WITH deleted AS (
            DELETE FROM processed_events
            WHERE processed_at < now() - interval '7 days'
            RETURNING 1
        )
        SELECT COUNT(*)::INT FROM deleted
        """
    )
    return {
        "outbox_deleted": int(outbox_deleted),
        "processed_events_deleted": int(processed_deleted),
    }


async def async_main() -> int:
    async with get_pg_connection() as connection:
        acquired = await connection.fetchval(
            "SELECT pg_try_advisory_lock($1::BIGINT)",
            ADVISORY_LOCK_KEY,
        )
        if not acquired:
            logger.info("Advisory lock занят, выход")
            return 0

        try:
            stats = await cleanup(connection)
            logger.info(
                "Очистка завершена: outbox=%s processed_events=%s",
                stats["outbox_deleted"],
                stats["processed_events_deleted"],
            )
            print(stats)
            return 0
        finally:
            await connection.fetchval(
                "SELECT pg_advisory_unlock($1::BIGINT)",
                ADVISORY_LOCK_KEY,
            )


def main() -> int:
    return asyncio.run(async_main())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")
    raise SystemExit(main())
