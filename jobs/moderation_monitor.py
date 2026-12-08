import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TextIO

from clients.postgres import get_pg_connection
from settings import settings

LOGS_DIR = Path(__file__).resolve().parent.parent / "logs"
LOG_FILE = LOGS_DIR / "moderation_monitor.log"
LOCK_FILE = LOGS_DIR / "moderation_monitor.lock"
PENDING_ALERT_S = 10 * 60


def try_acquire_lock(lock_path: Path) -> TextIO | None:
    try:
        import fcntl
    except ImportError:
        print("fcntl недоступен на этой платформе, lock пропущен", file=sys.stderr)
        return open(lock_path, "a+", encoding="utf-8")

    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(lock_path, "a+", encoding="utf-8")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    return handle


def release_lock(handle: TextIO | None) -> None:
    if handle is None:
        return
    try:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except ImportError:
        pass
    finally:
        handle.close()


async def collect_metrics() -> dict[str, Any]:
    checked_at = datetime.now(timezone.utc).isoformat()
    try:
        async with get_pg_connection() as connection:
            pending_count, oldest_pending_age = await connection.fetchrow(
                """
                SELECT
                    COUNT(*)::INT,
                    COALESCE(
                        EXTRACT(EPOCH FROM (now() - MIN(created_at))),
                        0
                    )::FLOAT
                FROM moderation_results
                WHERE status = 'pending'
                """
            )
            outbox_count, oldest_outbox_age = await connection.fetchrow(
                """
                SELECT
                    COUNT(*)::INT,
                    COALESCE(
                        EXTRACT(EPOCH FROM (now() - MIN(created_at))),
                        0
                    )::FLOAT
                FROM outbox
                WHERE published_at IS NULL
                """
            )
            failed_last_hour = await connection.fetchval(
                """
                SELECT COUNT(*)::INT
                FROM moderation_results
                WHERE status = 'failed'
                  AND processed_at >= now() - interval '1 hour'
                """
            )
    except Exception as exc:
        return {
            "checked_at": checked_at,
            "ok": False,
            "error": str(exc),
            "alert": False,
        }

    oldest_pending_age_s = float(oldest_pending_age) if pending_count else None
    oldest_outbox_age_s = float(oldest_outbox_age) if outbox_count else None
    alert = bool(oldest_pending_age_s is not None and oldest_pending_age_s > PENDING_ALERT_S)

    return {
        "checked_at": checked_at,
        "ok": True,
        "pending_count": int(pending_count),
        "oldest_pending_age_s": oldest_pending_age_s,
        "outbox_unpublished_count": int(outbox_count),
        "oldest_outbox_age_s": oldest_outbox_age_s,
        "failed_last_hour": int(failed_last_hour),
        "alert": alert,
    }


def write_log(record: dict[str, Any]) -> None:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    with LOG_FILE.open("a", encoding="utf-8") as file:
        file.write(json.dumps(record, ensure_ascii=False) + "\n")


async def async_main() -> int:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    lock = try_acquire_lock(LOCK_FILE)
    if lock is None:
        print("moderation_monitor уже запущен, выход")
        return 0
    try:
        record = await collect_metrics()
        write_log(record)
        print(json.dumps(record, ensure_ascii=False))
        return 0 if record.get("ok", False) else 1
    finally:
        release_lock(lock)


def main() -> int:
    return asyncio.run(async_main())


if __name__ == "__main__":
    raise SystemExit(main())
