# 📊 Monitoring & Analytics API

### Сервис сбора метрик, аналитики временных рядов и реалтайм-мониторинга на **TimescaleDB**, **Celery** и **Redis**.
### Это не простой CRUD с таймстемпами — это **полноценный аналитический бэкенд**, который принимает миллионы точек данных, агрегирует их на лету и превращает в дашборды, алерты и отчёты.

---

## 💼 Зачем это бизнесу

### Каждая секунда простоя стоит денег. Каждая аномалия в метриках — потенциальный инцидент. Этот сервис решает конкретную бизнес-задачу:

- ### **Видеть проблемы до того, как их увидят пользователи** — алерты с p95/p99-порогами срабатывают за секунды, а не когда позвонит клиент

- ### **Принимать решения на основе данных** — не "кажется, что стало медленнее", а "p95 latency /checkout вырос с 200ms до 500ms за последний час"

- ### **Хранить историю и строить тренды** — автоматический downsampling: детальные данные за неделю, часовые агрегаты за год, дневные — навсегда

- ### **Не платить за Datadog/New Relic** — self-hosted решение без vendor lock-in, с полным контролем над данными и стоимостью

### Кому это полезно:

- #### **SaaS-продукты** — мониторинг API latency, error rate, throughput по каждому эндпоинту
- #### **E-commerce** — отслеживание конверсий, скорости checkout, аномалий в платежах
- #### **Инфраструктурные команды** — единая точка сбора метрик с десятков микросервисов
- #### **Стартапы** — замена дорогих observability-платформ на собственный инструмент

---

## 🏆 Сильные стороны проекта

- ### **Production-grade time-series бэкенд** — не игрушечный API, а система, спроектированная для работы с миллионами data points: hypertables, continuous aggregates, retention policies, кеширование через Redis

- ### **Полный цикл данных** — от ingestion (приём) через aggregation (предагрегация min/max/avg/p95/p99) до visualization (дашборды с виджетами) и alerting (пороговые алерты с cooldown и историей)

- ### **Асинхронный ingestion pipeline** — API отвечает за 5ms (202 Accepted), тяжёлая запись в БД идёт через Celery. Dead letter queue для потерянных событий, retry с exponential backoff

- ### **Промышленный rate limiting** — Token Bucket на Redis с per-endpoint лимитами и `Retry-After` заголовком, а не наивный счётчик

- ### **Строгая layered архитектура** — API → Service → Repository с dependency injection, ни один route не знает о SQL, ни один репозиторий не знает о HTTP

- ### **6000+ строк бизнес-логики, 7000+ строк тестов** — 269 тестов на трёх уровнях (unit, integration, API), integration-тесты на реальных TimescaleDB и Redis через testcontainers

- ### **Кастомный TimescaleDB-образ** — PostgreSQL 16 + TimescaleDB 2.25 + timescaledb_toolkit 1.22 для percentile_agg/approx_percentile в continuous aggregates

- ### **JWT + API Keys аутентификация** — stateless авторизация, rate limit tiers, SHA-256 хеширование ключей

---

## 🚀 Технологический стек

- **Python 3.12**

- **Flask 3.1** — HTTP API с blueprint-based routing

- **TimescaleDB 2.25** (PostgreSQL 16 + toolkit 1.22) — time-series хранилище с hypertables и continuous aggregates

- **Redis 7.4** — кеш агрегатов, брокер Celery, rate limiting state

- **Celery 5.6** — асинхронный ingestion, периодические задачи (beat)

- **SQLAlchemy 2.0** — ORM для реляционных данных, Core API для time-series записей

- **Alembic** — миграции БД + создание hypertables и continuous aggregates

- **Marshmallow 3.x + flask-smorest** — валидация, сериализация, автогенерация OpenAPI

- **flask-jwt-extended** — JWT Bearer token аутентификация

- **structlog** — структурное логирование (JSON в prod, цветной текст в dev)

- **Docker / Docker Compose** — оркестрация 5 контейнеров с healthchecks

- **pytest / testcontainers** — unit, integration и API-тесты на реальной инфраструктуре

---

## 🧠 Архитектура

#### 🏗️ Layered Architecture + Repository Pattern — чёткое разделение ответственности с однонаправленными зависимостями.

```
┌──────────────────────────────────────────────────────────────┐
│                      API Layer (Flask)                        │
│   Blueprints, маршрутизация, валидация, сериализация         │
├──────────────────────────────────────────────────────────────┤
│                      Service Layer                            │
│   Бизнес-логика, оркестрация, правила агрегации              │
├──────────────────────────────────────────────────────────────┤
│                    Repository Layer                            │
│   Доступ к данным: TimescaleDB, Redis                        │
├──────────────────────────────────────────────────────────────┤
│                   Background Layer (Celery)                    │
│   Ingestion, агрегация, алерты, очистка, экспорт             │
└──────────────────────────────────────────────────────────────┘
```

### 📦 Поток данных: запись метрик

```
Client ──► POST /metrics/events ──► Rate Limit (Redis) ──► Validate ──► 202 Accepted
                                                               │
                                                          Celery Queue
                                                               │
                                                          ▼ Worker ▼
                                                               │
                                              ┌────────────────┼────────────────┐
                                              ▼                ▼                ▼
                                        TimescaleDB      Redis Cache     Dead Letter
                                       (raw events)     (realtime)     (on failure)
```

### 📦 Поток данных: чтение аналитики

```
Client ──► GET /analytics/dashboard/24h ──► Rate Limit ──► Service Layer
                                                               │
                                                         Cache hit? ──► Redis ──► 200 OK
                                                               │
                                                         Cache miss:
                                                               │
                                                    Continuous Aggregates
                                                        (TimescaleDB)
                                                               │
                                                      Set Cache ──► 200 OK
```

---

## 📂 Структура проекта

```
monitoring_analytics_api/
├── src/
│   ├── wsgi.py                          # WSGI entry point (gunicorn)
│   └── app/
│       ├── __init__.py                  # Application factory: create_app()
│       ├── config.py                    # Dev / Test / Prod конфигурации
│       ├── extensions.py                # SQLAlchemy, Redis, JWT
│       │
│       ├── api/                         # 7 blueprints
│       │   ├── metrics/                 # POST /metrics/events, /metrics/custom
│       │   ├── analytics/               # GET /analytics/dashboard, reports, realtime
│       │   ├── alerts/                  # CRUD /alerts/rules, GET /alerts/history
│       │   ├── dashboards/              # CRUD /dashboards
│       │   ├── export/                  # POST /export/csv, /export/json, status, download
│       │   ├── auth/                    # POST /auth/token (API key → JWT)
│       │   └── admin/                   # GET /admin/health, /admin/metrics
│       │
│       ├── services/                    # Бизнес-логика (7 сервисов)
│       ├── repositories/               # Доступ к данным (5 репозиториев)
│       ├── models/                      # SQLAlchemy модели (8 моделей)
│       ├── tasks/                       # Celery tasks (5 модулей, 8 задач)
│       ├── middleware/                  # Rate limiter, error handler, request logger
│       └── common/                      # Exceptions, ID utils, pagination, validators
│
├── migrations/                          # 5 Alembic миграций
├── tests/                               # 269 тестов, 38 файлов
│   ├── unit/                            # Services, middleware, утилиты (моки)
│   ├── integration/                     # Repositories, tasks (testcontainers)
│   └── api/                             # Endpoints end-to-end
│
├── docker/timescaledb/                  # Кастомный образ с toolkit
├── scripts/                             # seed_data.py, wait_for_services.py
├── Dockerfile                           # Multi-stage build
└── docker-compose.yml                   # 5 сервисов: api, worker, beat, timescaledb, redis
```

---

# ✅ Реализованный функционал

## 📈 Сбор и хранение метрик

- ### **Batch ingestion событий** — до 1000 событий за запрос, асинхронная запись через Celery

- ### **Кастомные метрики** — counter, gauge, histogram с типизацией и валидацией

- ### **Hypertables** — автоматическое партиционирование по времени, GIN-индексы на JSONB-теги

- ### **Continuous aggregates** — предагрегация min/max/avg/p95/p99 на уровнях 1m → 1h → 1d

- ### **Retention policies** — raw: 7 дней, 1m: 30 дней, 1h: 365 дней, 1d: без ограничений

---

## 📊 Аналитика и визуализация

- ### **Dashboard API** — агрегированные метрики за 1h/6h/24h/7d/30d/90d с автовыбором гранулярности

- ### **Reports** — детальные отчёты по метрикам с группировкой по тегам и пагинацией

- ### **Realtime** — метрики за последние 5 минут из Redis-кеша, trend detection (up/down/stable)

- ### **Кеширование** — Redis-кеш аналитических запросов с TTL, зависящим от timerange

---

## 🔔 Алерты

- ### **Гибкие правила** — порог по avg/min/max/p95/p99/count/sum с операторами gt/gte/lt/lte/eq

- ### **Временные окна** — проверка условия за 1m/5m/15m/1h

- ### **3 severity-уровня** — info, warning, critical

- ### **Cooldown** — защита от flood алертов (1–1440 минут настраиваемый cooldown)

- ### **Idempotency** — двухуровневая защита от дубликатов: partial unique index в БД + Redis idempotency key

- ### **Auto-resolve** — автоматическое разрешение алертов когда условие больше не выполняется

- ### **Полная история** — triggered_at, resolved_at, triggered_value, threshold на момент срабатывания

---

## 📋 Дашборды

- ### **CRUD дашбордов** — создание, обновление, удаление с уникальными именами

- ### **Виджеты** — 4 типа (timeseries, counter, gauge, table), до 20 на дашборд

- ### **Grid layout** — позиционирование виджетов в 12-колоночной сетке (x, y, w, h)

- ### **Фильтрация по тегам** — каждый виджет привязан к метрике с опциональным фильтром

---

## 📤 Экспорт данных

- ### **CSV и JSON Lines** — асинхронный экспорт через Celery task

- ### **Статус-трекинг** — processing → completed / failed с progress-данными

- ### **Скачивание** — GET /export/{id}/download с правильным Content-Type

- ### **TTL** — автоматическое удаление истёкших файлов экспорта

---

## 🛡️ Безопасность и надёжность

- ### **JWT аутентификация** — API-ключ → JWT Bearer token, stateless проверка

- ### **Rate limiting** — Token Bucket на Redis, per-endpoint лимиты (ingestion: 1000/min, read: 100/min)

- ### **Retry с backoff** — exponential backoff до 5 минут + jitter для предотвращения thundering herd

- ### **Dead letter queue** — потерянные события записываются в `failed_events` через raw connection для ручного разбора

- ### **Health checks** — GET /admin/health проверяет TimescaleDB, Redis, Celery с latency-метриками

- ### **Единый формат ошибок** — все ошибки возвращаются в стандартизированном JSON с кодами (VALIDATION_ERROR, NOT_FOUND, RATE_LIMITED...)

---

## ⚙️ Background Processing

### 8 Celery tasks, 5 периодических задач:

| Задача | Расписание | Описание |
|--------|-----------|----------|
| `process_events_batch` | по запросу | Bulk insert событий в TimescaleDB |
| `process_custom_metrics` | по запросу | Запись кастомных метрик |
| `refresh_continuous_aggregates` | каждую 1 мин | Обновление материализованных представлений |
| `update_realtime_cache` | каждые 15 сек | Обновление realtime-данных в Redis |
| `check_alert_rules` | каждую 1 мин | Проверка пороговых значений |
| `resolve_alerts` | каждые 5 мин | Auto-resolve неактуальных алертов |
| `cleanup_expired_data` | каждый час | Очистка истёкших файлов и данных |
| `generate_export` | по запросу | Стриминг данных в CSV/JSON |

---

## 🐳 Docker Compose окружение

- ### **5 контейнеров** с `depends_on` и healthchecks

- ### **Один `docker compose up`** — миграции запускаются автоматически перед стартом API

- ### **Кастомный TimescaleDB-образ** — PostgreSQL 16 + timescaledb + timescaledb_toolkit

| Контейнер | Роль |
|-----------|------|
| api | Flask + Gunicorn (4 workers) |
| worker | Celery worker (4 concurrent) |
| beat | Celery Beat (periodic scheduler) |
| timescaledb | Кастомный образ с toolkit |
| redis | Кеш + брокер + rate limiting |

---

## 🧪 Тестирование

### 🗂️ Три уровня тестов — 269 тестов, 38 файлов:

```
tests/
├── unit/                      # Services, middleware, утилиты — моки репозиториев
├── integration/               # Repositories, tasks — реальные TimescaleDB + Redis
└── api/                       # Endpoints — полный HTTP → DB → Response цикл
```

## ✅ Покрыто тестами

- ### Все 7 сервисов — бизнес-логика, edge cases, ошибки

- ### Все 3 middleware — rate limiter, error handler, request logger

- ### Репозитории — bulk insert, continuous aggregates, Redis-операции

- ### Celery tasks — ingestion pipeline, агрегация, full pipeline e2e

- ### API-эндпоинты — metrics, analytics, alerts, dashboards, export, admin

- ### Утилиты — exceptions, pagination, time ranges

> ### Integration-тесты поднимают **реальные TimescaleDB и Redis** через testcontainers — никаких моков инфраструктуры.

---

## 🧩 Ключевые архитектурные решения

- ### **TimescaleDB вместо InfluxDB** — стандартный SQL, один движок для time-series и реляционных данных, continuous aggregates из коробки

- ### **Token Bucket вместо Fixed Window** — контролируемый burst для batch ingestion, корректное поведение на границах окон

- ### **Fire-and-forget ingestion** — API отвечает за миллисекунды, тяжёлая запись в БД — через Celery с гарантиями (acks_late, reject_on_worker_lost)

- ### **Каскадные агрегаты** — raw → 1m → 1h → 1d, каждый уровень строится поверх предыдущего, а не пересчитывается из raw

- ### **DI через конструкторы** — сервисы создаются через `@classmethod create()`, репозитории инжектируются, ни одного глобального состояния

- ### **Core API для hypertables** — SQLAlchemy ORM для реляционных таблиц, Core `insert().values()` для time-series (composite PK + implicit_returning=False)

---

## ▶️ Запуск проекта

### Полный стек
```bash
docker compose up --build
```

### Только инфраструктура + Flask локально
```bash
docker compose up -d timescaledb redis
flask --app "src.app:create_app()" run --debug --port 8000
```

### Celery (локально)
```bash
celery -A src.app.tasks worker --loglevel=debug
celery -A src.app.tasks beat --loglevel=debug
```

### Seed-данные
```bash
python scripts/seed_data.py
```

### Тесты
```bash
pytest                                          # Все 269 тестов
pytest tests/unit                               # Unit-тесты
pytest tests/integration                        # Integration (нужен Docker)
pytest tests/api                                # API-тесты
pytest --cov=src/app --cov-report=term-missing  # С покрытием
```

### Линтер и типы
```bash
ruff check src/ tests/                          # 0 ошибок
ruff format src/ tests/                         # 0 изменений
mypy src/                                       # 0 ошибок (strict mode)
```

---

## 📡 API Endpoints

### Базовый путь: `/api/v1`

| Метод | Эндпоинт | Описание |
|-------|----------|----------|
| `POST` | `/metrics/events` | Batch ingestion событий (до 1000) |
| `POST` | `/metrics/custom` | Кастомные метрики (counter/gauge/histogram) |
| `GET` | `/analytics/dashboard/{timerange}` | Агрегаты за период с автогранулярностью |
| `GET` | `/analytics/reports/{metric_type}` | Детальный отчёт с группировкой по тегам |
| `GET` | `/analytics/realtime` | Realtime-метрики из Redis (5 мин окно) |
| `POST` | `/alerts/rules` | Создание правила алерта |
| `GET` | `/alerts/rules` | Список правил с фильтрацией |
| `PUT` | `/alerts/rules/{rule_id}` | Обновление правила |
| `DELETE` | `/alerts/rules/{rule_id}` | Удаление правила |
| `GET` | `/alerts/history` | История срабатываний |
| `POST` | `/dashboards` | Создание дашборда с виджетами |
| `GET` | `/dashboards` | Список дашбордов |
| `GET` | `/dashboards/{id}` | Получение дашборда с виджетами |
| `PUT` | `/dashboards/{id}` | Обновление дашборда |
| `DELETE` | `/dashboards/{id}` | Удаление дашборда |
| `POST` | `/export/csv` | Асинхронный экспорт в CSV |
| `POST` | `/export/json` | Асинхронный экспорт в JSON Lines |
| `GET` | `/export/{id}/status` | Статус экспорта |
| `GET` | `/export/{id}/download` | Скачивание файла |
| `POST` | `/auth/token` | Получение JWT по API-ключу |
| `GET` | `/admin/health` | Health check всех сервисов |
| `GET` | `/admin/metrics` | Внутренние метрики API |

---

## 🔮 Что можно развить дальше

### Проект намеренно оставлен **расширяемым**:

- #### WebSocket/SSE стриминг — realtime-обновления дашбордов без polling

- #### Grafana-совместимость — data source plugin для интеграции с существующими инструментами

- #### Anomaly detection — автоматическое обнаружение аномалий на основе исторических паттернов

- #### Multi-tenancy — изоляция данных и лимитов по организациям

- #### Горизонтальное масштабирование — Celery autoscaling, read replicas TimescaleDB

- #### Prometheus exporter — экспорт внутренних метрик API в Prometheus-формате

---

## 🏁 Итог

### Этот проект — не "ещё одна обёртка над базой данных", а:

- #### полноценный **аналитический бэкенд для time-series данных** — от приёма до визуализации

- #### демонстрация работы с **TimescaleDB на уровне, выходящем за рамки стандартного PostgreSQL** — hypertables, continuous aggregates, percentile_agg, retention policies

- #### система с **промышленными гарантиями** — retry, dead letter queue, idempotency, rate limiting

- #### код, написанный для **чтения и поддержки** — строгая типизация (mypy strict), layered архитектура, 269 тестов

> #### Система готова к деплою: `docker compose up` поднимает полный стек с автоматическими миграциями.

---
