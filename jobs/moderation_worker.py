import asyncio
import json
import logging
import random
import signal
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import asyncpg
from aiokafka import AIOKafkaConsumer, AIOKafkaProducer, ConsumerRecord
from aiokafka.errors import KafkaError

from clients.kafka import get_kafka_consumer, get_kafka_producer
from clients.postgres import get_pg_connection
from clients.redis import get_redis_connection
from exceptions import PermanentModerationError, TemporaryModerationError
from repositories.items import ItemRepository
from repositories.moderation import ModerationRepository
from services.predict import PredictService, athink_delay
from settings import settings
from storages.prediction_cache import PredictionCacheStorage

MAX_ATTEMPTS = 3
BACKOFF_BASE_S = 0.5
BACKOFF_MAX_S = 10.0
BACKOFF_JITTER_S = 0.5

logger = logging.getLogger("moderation_worker")
predict_service = PredictService()


def parse_event(raw: bytes | dict[str, Any]) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PermanentModerationError(f"Невалидное сообщение: {exc}") from exc


def backoff_delay(attempt: int) -> float:
    return min(BACKOFF_BASE_S * (2**attempt), BACKOFF_MAX_S) + random.uniform(
        0,
        BACKOFF_JITTER_S,
    )


async def handle_event(
    connection: asyncpg.Connection,
    event: dict[str, Any],
    moderation_repo: ModerationRepository,
) -> bool:
    try:
        event_id = str(event["event_id"])
        task_id = int(event["task_id"])
        item_id = int(event["item_id"])
        UUID(event_id)
    except (KeyError, TypeError, ValueError) as exc:
        raise PermanentModerationError(f"Невалидный payload: {exc}") from exc

    try:
        async with connection.transaction():
            is_new = await moderation_repo.try_mark_event_processed(connection, event_id)
            if not is_new:
                return False

            try:
                data = await ItemRepository.get_for_predict_on_connection(connection, item_id)
            except asyncpg.PostgresError as exc:
                raise TemporaryModerationError(str(exc)) from exc

            if data is None:
                raise PermanentModerationError(f"Объявление {item_id} не найдено")

            await athink_delay()
            is_violation = predict_service.has_violation(
                data.is_verified_seller,
                data.images_qty,
            )
            await moderation_repo.mark_completed(connection, task_id, is_violation)
            return True
    except (PermanentModerationError, TemporaryModerationError):
        raise
    except asyncpg.PostgresError as exc:
        raise TemporaryModerationError(str(exc)) from exc


async def handle_with_retry(
    connection: asyncpg.Connection,
    event: dict[str, Any],
    moderation_repo: ModerationRepository,
) -> bool:
    last_error: TemporaryModerationError | None = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return await handle_event(connection, event, moderation_repo)
        except TemporaryModerationError as exc:
            last_error = exc
            if attempt >= MAX_ATTEMPTS:
                break
            delay = backoff_delay(attempt)
            logger.warning(
                "Временная ошибка (попытка %s/%s): %s; sleep %.2fs",
                attempt,
                MAX_ATTEMPTS,
                exc,
                delay,
            )
            await asyncio.sleep(delay)
    assert last_error is not None
    raise last_error


async def send_to_dlq(
    producer: AIOKafkaProducer,
    msg: ConsumerRecord,
    error: Exception,
    attempts: int,
) -> None:
    original: Any
    try:
        original = parse_event(msg.value)
    except PermanentModerationError:
        original = msg.value.decode("utf-8", errors="replace") if isinstance(msg.value, bytes) else msg.value

    key = msg.key.decode("utf-8") if msg.key else None
    body = {
        "error_type": type(error).__name__,
        "error": str(error),
        "attempts": attempts,
        "failed_at": datetime.now(timezone.utc).isoformat(),
        "source": {
            "topic": msg.topic,
            "partition": msg.partition,
            "offset": msg.offset,
        },
        "original": original,
    }
    await producer.send_and_wait(
        settings.moderation_requests_dlq_topic,
        key=key,
        value=body,
    )


async def process_message(
    connection: asyncpg.Connection,
    dlq_producer: AIOKafkaProducer,
    msg: ConsumerRecord,
    moderation_repo: ModerationRepository,
) -> None:
    key = msg.key.decode("utf-8") if msg.key else None
    logger.info(
        "Получено сообщение: partition=%s offset=%s key=%s",
        msg.partition,
        msg.offset,
        key,
    )

    attempts = 0
    event: dict[str, Any] | None = None
    try:
        event = parse_event(msg.value)
        attempts = MAX_ATTEMPTS
        processed = await handle_with_retry(connection, event, moderation_repo)
        if processed:
            logger.info("Обработано: event_id=%s task_id=%s", event.get("event_id"), event.get("task_id"))
        else:
            logger.info(
                "Пропуск дубля: event_id=%s уже в processed_events",
                event.get("event_id"),
            )
    except (PermanentModerationError, TemporaryModerationError) as error:
        attempts_used = 1 if isinstance(error, PermanentModerationError) else MAX_ATTEMPTS
        logger.error("Не удалось обработать сообщение: %s", error)
        await send_to_dlq(dlq_producer, msg, error, attempts_used)
        task_id = None
        if event is not None:
            try:
                task_id = int(event["task_id"])
            except (KeyError, TypeError, ValueError):
                task_id = None
        if task_id is not None:
            await moderation_repo.mark_failed(connection, task_id, str(error))
    except Exception as error:
        logger.exception("Неожиданная ошибка: %s", error)
        await send_to_dlq(dlq_producer, msg, error, attempts or MAX_ATTEMPTS)
        if event is not None and "task_id" in event:
            try:
                await moderation_repo.mark_failed(connection, int(event["task_id"]), str(error))
            except Exception:
                logger.exception("Не удалось пометить задачу failed")


def install_signal_handlers(stop: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()

    def request_stop() -> None:
        if not stop.is_set():
            logger.info("Получен сигнал остановки, дообрабатываем текущее сообщение")
            stop.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, request_stop)
        except (NotImplementedError, RuntimeError, AttributeError):
            try:
                signal.signal(sig, lambda *_args: request_stop())
            except (ValueError, OSError):
                pass


async def run_once(stop: asyncio.Event) -> None:
    async with (
        get_pg_connection() as connection,
        get_redis_connection() as redis,
        get_kafka_producer() as dlq_producer,
        get_kafka_consumer(
            settings.moderation_requests_topic,
            settings.moderation_consumer_group,
        ) as consumer,
    ):
        moderation_repo = ModerationRepository(cache=PredictionCacheStorage(redis))
        logger.info(
            "Читаем %s в группе %s",
            settings.moderation_requests_topic,
            settings.moderation_consumer_group,
        )
        while not stop.is_set():
            try:
                msg = await asyncio.wait_for(consumer.getone(), timeout=1.0)
            except asyncio.TimeoutError:
                continue
            await process_message(connection, dlq_producer, msg, moderation_repo)
            await consumer.commit()
        logger.info("Graceful shutdown: offset закоммичен, consumer/producer закрываются")


async def main() -> int:
    stop = asyncio.Event()
    install_signal_handlers(stop)

    while not stop.is_set():
        try:
            await run_once(stop)
            return 0
        except KafkaError as error:
            if stop.is_set():
                return 0
            logger.warning("Kafka недоступна (%s), повтор через 5 с", error)
            await asyncio.sleep(5)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")
    raise SystemExit(asyncio.run(main()))
