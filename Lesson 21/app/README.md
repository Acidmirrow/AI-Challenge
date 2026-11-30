# Урок 21 — Индексация документов

Локальный корпус документов индексируется двумя стратегиями нарезки. Для каждого
чанка сохраняются метаданные и 384-мерный эмбеддинг; оба индекса лежат в SQLite.

## Что внутри

- `api/app/corpus.py` — загрузка `.md/.txt/.py/.pdf` и статистика корпуса.
- `api/app/chunking.py` — fixed/structure chunking и метрики разрывов.
- `api/app/embedding.py` — локальный детерминированный эмбеддер.
- `api/app/storage.py` — два SQLite-индекса и JSON-summary.
- `api/app/indexer.py` — сборка индексов и поиск.
- `front/lesson21_page.py` — сравнение, просмотр чанков и поиск.

## Корпус и стратегии

- 3 источника: PDF AI-Disrupt PDLC (`aipdlc.ru/.../whitepaper_full_ru.pdf`),
  статья Диасофт о SDLC/PDLC и ключевые страницы QA Bible
  (`vladislaveremeev.gitbook.io/qa_bible`).
- ~526k символов, ~292 страницы.
- `fixed`: окна 800 символов с перекрытием 100.
- `structure`: заголовки/разделы Markdown и функции/классы кода, максимум 1200.

Сравнение на текущем корпусе:

| | fixed | structure |
|---|---:|---:|
| чанков | 753 | 713 |
| разрывы предложений | 719 | 255 |
| разрывы функций | 0 | 0 |
| разрывы таблиц/списков | 9 | 0 |
| без контекста | 392 | 2 |

## Запуск

Изолированно:

```bash
docker compose -f "Lesson 21/app/docker-compose.yml" up -d --build
```

API `8021`, UI `8521`. В общем UI — раздел «Индексация документов (урок 21)».

## Проверка

```bash
curl http://localhost:8021/api/comparison
curl -X POST http://localhost:8021/api/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"MCP","strategy":"fixed","top_k":3}'
```

Тесты:

```bash
docker compose -f "Lesson 21/app/docker-compose.yml" run --rm api python -m pytest -q
```

Текущий результат: **5 passed**.
