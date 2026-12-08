# backend-avito

Сервис модерации объявлений: синхронный `/predict`, `/simple_predict` и асинхронный сценарий через outbox + Kafka.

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
```

Redpanda Console: http://localhost:8080  
pgAdmin: http://localhost:5050 (`admin@admin.com` / `admin`)

## Тесты

```bash
# быстрые смоки
pytest -m smoke

# интеграционные
pytest -m integration

# всё
pytest
```

## Аудит через BackgroundTasks (п. 8)

Если сервис перезапустится сразу после ответа `/predict` или `/simple_predict`, запись в `logs/predictions.jsonl` может не появиться: `BackgroundTasks` выполняется в памяти процесса после ответа и не переживает рестарт. Для задач модерации так не делаем, нужна гарантия доставки, поэтому пишем задачу и событие в БД (outbox) в одной транзакции и обрабатываем отдельным воркером.
