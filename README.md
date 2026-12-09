# backend-avito

Сервис модерации объявлений: синхронный `/predict`, `/simple_predict`, асинхронный сценарий через outbox + Kafka, кэш результатов в Redis и закрытие объявлений `/close`.

## Поднять окружение

```bash
docker compose up -d --wait
pip install -r requirements.txt
pgmigrate -d db -t latest migrate
sh docker/redpanda/create_topics.sh
```

## Запуск процессов

```bash
# API
fastapi dev

# Outbox → Kafka
python -m jobs.outbox_relay

# Воркер модерации
python -m jobs.moderation_worker

# Мониторинг
python -m jobs.moderation_monitor

# Чистка outbox
python -m jobs.outbox_cleanup
```

Redpanda Console: http://localhost:8080  
pgAdmin: http://localhost:5050 (`admin@admin.com` / `admin`)  
Redis: `localhost:6379`

## Масштабирование воркеров

Три процесса `python -m jobs.moderation_worker` в группе `moderation-worker` делят 3 партиции топика `moderation.requests` по одной на воркер:

![Consumer group moderation-worker](docs/consumer-groups-moderation-worker.png)

Порядок обработки задач одного объявления сохраняется: в outbox ключ сообщения `item_id`, поэтому все события одного item попадают в одну партицию (`hash(key) % 3`). Партицию читает только один consumer в группе, внутри партиции порядок offset'ов сохраняется.

## Тесты

```bash
# юнит-тесты
pytest -m "not integration"

# интеграционные
pytest -m integration

# всё
pytest
```

## Аудит через BackgroundTasks (п. 8)

Если сервис перезапустится сразу после ответа `/predict` или `/simple_predict`, запись в `logs/predictions.jsonl` может не появиться: `BackgroundTasks` выполняется в памяти процесса после ответа и не переживает рестарт. Для задач модерации так не делаем, нужна гарантия доставки, поэтому пишем задачу и событие в БД (outbox) в одной транзакции и обрабатываем отдельным воркером.
