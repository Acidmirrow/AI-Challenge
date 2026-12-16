# Урок 33 · Мониторинг и агент-наблюдатель

**Personal Notion** — отдельный сервис из урока 31, поэтому мониторинг и агент-наблюдатель
живут в его репозитории и разворачиваются вместе с ним. В AI Challenge остаётся
информационная вкладка `shared_front/lesson33_page.py`; отдельного API, порта и маршрута
gateway у вкладки нет.

## Стек и размещение

- **Prometheus** — нативный Linux-бинарник без Docker/sudo/pip. `deploy/native/start_monitoring.sh`
  скачивает фиксированную версию (`PROMETHEUS_VERSION`, по умолчанию `2.55.1`) в
  `$APP_DIR/monitoring`, подставляет порт сервиса в `prometheus.yml` и слушает только
  `127.0.0.1:9090`. `restart.sh` поднимает Prometheus после приложения; строка `@reboot`
  перезапускает `restart.sh`, поэтому после перезагрузки VPS поднимаются и сервис, и мониторинг.
- **`/metrics`** на порту сервиса отдаёт агрегаты Prometheus text exposition.
  Пользовательские тексты и секреты в метрики не попадают.
- **SQLite** хранит детальные события модели (`ai_events`) для period-запросов, топов
  дорогих/медленных запросов и ошибок; `/metrics` строится из тех же событий.
- **Watcher** — фоновая asyncio-задача в FastAPI; сам ходит в HTTP monitoring API,
  генерирует отчёты и тревоги и доставляет их в канал.

## Метрики каждого запроса к модели

`backend/app/ai.py` оборачивает `enrich` (разбор заметки), `complete` (ход агента) и
follow-up после подтверждения:

| Поле | Назначение |
|---|---|
| `kind` | `enrich`, `chat`, `followup` |
| `model` | зафиксированная модель `deepseek-v4.1-flash` |
| `prompt_tokens`, `completion_tokens`, `total_tokens` | из `usage` ответа провайдера |
| `cost_usd` | расчёт по `AI_PRICE_INPUT_PER_1M` / `AI_PRICE_OUTPUT_PER_1M` (по умолчанию 0.28 / 0.42 $ за 1M) |
| `duration_ms` | фактическое время запроса, включая повторные попытки |
| `tools` | инструменты, выбранные моделью в этом ответе |
| `status`, `error_type` | `ok` / `error` и класс ошибки без текста исключения |
| `retries` | число повторных попыток (повтор при transport error и 429/5xx) |

Тексты заметок, сообщений и промптов не сохраняются. Владелец задаётся тем же
`owner`, что и для заметок, поэтому чтение метрик изолировано.

## Monitoring API

Все `/api/monitoring/*` требуют обычную авторизацию Personal Notion; `/metrics` публичный,
как и `/api/health`, и не содержит персональных данных.

| Метод | Путь | Назначение |
|---|---|---|
| GET | `/metrics` | Prometheus exposition |
| GET | `/api/monitoring/summary?period=24h` | запросы, ошибки, доля ошибок, повторы, токены, стоимость, avg/p95, инструменты, топы |
| GET | `/api/monitoring/requests?period=24h&sort=cost\|duration&limit=10` | запросы за период |
| GET | `/api/monitoring/errors?period=24h` | ошибки по типам и последние ошибки |
| GET | `/api/monitoring/alerts?limit=20` | тревоги наблюдателя |
| GET | `/api/monitoring/reports?limit=10` | сводки наблюдателя |
| GET | `/api/monitoring/status` | настройки watcher (без секретов), Prometheus, последние отчёт/тревога |
| POST | `/api/monitoring/report` | сформировать сводку сейчас |
| POST | `/api/monitoring/check` | проверить тревоги сейчас |

Периоды: `15m`, `1h`, `6h`, `24h`, `7d`, `30d`. Ответы не содержат текстов заметок/чата,
URL webhook и токенов.

## Агент-наблюдатель

- Инструменты агента: `monitoring_summary`, `monitoring_requests`, `monitoring_errors`,
  `monitoring_alerts`. Они вызывают monitoring API по HTTP с серверной сессией, а не
  читают SQLite напрямую. Модель обязана отвечать по цифрам из API и не выдумывать метрики.
- Примеры вопросов в чате: «Что с сервисом?», «Сколько потратили за сутки?», «Какие запросы
  самые дорогие и медленные?», «Что сломалось?».
- Фоновая задача watcher по умолчанию формирует сводку раз в 6 часов
  (`WATCHER_REPORT_INTERVAL_S=21600`) и при старте сервиса; текст содержит расход, токены,
  долю ошибок, инструменты, самые дорогие и медленные запросы.
- Канал доставки по умолчанию — панель **«Мониторинг»** в веб- и мобильном фронте
  Personal Notion (сохраняется в `watch_reports`/`watch_alerts`). Если задан
  `WATCHER_WEBHOOK_URL`, туда уходит Slack-совместимый POST `{"text": "..."}`; адрес
  webhook хранится только в server-side `.env` VPS.
- Тревоги: всплеск ошибок (не меньше `WATCHER_MIN_REQUESTS`, по умолчанию 3, и доля ошибок
  не ниже `WATCHER_ERROR_RATE_THRESHOLD`, по умолчанию 0.2, за 15 минут) и превышение
  бюджета (`WATCHER_BUDGET_USD`, по умолчанию 5.0 $ за 24 часа). Проверка — каждые 30 секунд,
  cooldown — 900 секунд; повторные тревоги не дублируются.
- В тестах используется fake monitoring API и `AI_MOCK=1`; режим `AI_MOCK=1` не заменяет
  реальную проверку live-модели на VPS.

## Проверка «сломайте намеренно»

1. Локально в тестах ошибка провайдера записывается как `status=error` с `error_type` и
   `retries`; `check_alerts` формирует `error_spike`, а `monitoring_errors` показывает
   разрез по типам; `monitoring_summary` — долю ошибок и самые медленные запросы.
2. На VPS можно временно нарушить доступность провайдера или ужесточить порог, не меняя
   секреты в клиенте; после восстановления сервиса watcher и агент снова отвечают по
   метрикам. Секреты и тексты ошибок провайдера в UI/логи не выводятся.
3. Агент не «гадает»: ответ содержит числа из `/api/monitoring/*`, а не предположения.

## Проверено локально

- Backend Personal Notion: **26 passed** (включая 5 новых тестов мониторинга).
- `npm run typecheck`, `npm run build:web` — успешно.
- Локальный запуск FastAPI c `WATCHER_ENABLED=1`: watcher сам сходил в monitoring API,
  создал стартовую сводку, `/api/monitoring/summary` и `/metrics` ответили `200`;
  AI-чат с вопросом «Что с сервисом?» вызвал `monitoring_summary` и вернул цифры.
- Агент и UI проверены на одном backend; веб и `/mobile.html` используют общий `Workspace`.
- Memory Guardian review: [lesson-33-memory-review.md](../reviews/lesson-33-memory-review.md).

Развёртывание обновлённого Personal Notion и Prometheus на VPS выполняется workflow
репозитория Personal Notion (build + SSH + `restart.sh` + проверка `127.0.0.1:9090/-/ready`
и `/metrics`).

## Живая проверка на VPS (2026-12-16)

- Деплой Personal Notion: workflow `49839886988` — **success**, включая шаги `Verify public health` и `Verify monitoring`.
- Prometheus запущен рядом с сервисом (`/var/www/ai/data/ai-inbox/monitoring/prometheus`), отвечает
  `Prometheus Server is Ready.`; target `personal-notion` — `up`.
- `/metrics` отдаёт `personal_notion_up 1` и счётчики запросов/токенов/стоимости/инструментов/ошибок.
- Watcher активен, стартовая сводка создана; панель «Мониторинг» видна в веб- и мобильном фронте
  и показывает запросы, ошибки, расход, инструменты, топ запросов и сводку.
- Живой вопрос агенту «Что с сервисом? Сколько потратили за сутки и какие запросы самые медленные?»
  вернул `tools: monitoring_summary, monitoring_requests, monitoring_errors, monitoring_alerts`
  и ответ с цифрами из monitoring API.
- **Намеренная ошибка:** в метрики временно внесены 4 тестовые ошибки модели (`InjectedFault`,
  с повторами), затем `POST /api/monitoring/check` создал критическую тревогу `error_spike`
  («4 из 9 запросов, 44% за 15 минут»). На вопрос «Что сломалось? Что показывают метрики сервиса?»
  агент сам вызвал `monitoring_summary`, `monitoring_errors`, `monitoring_alerts` и нашёл
  проблему: 4 ошибки `InjectedFault`, долю ошибок, повторы, время и тревогу, а не гадал.
  Тестовые события и тревога после проверки удалены; метрики снова показывают 0 ошибок.
- Временный webhook не задавался; отчёты и тревоги доставлялись во встроенный канал
  (панель «Мониторинг»); `WATCHER_WEBHOOK_URL` поддерживается server-side `.env`.
