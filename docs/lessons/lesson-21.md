# Урок 21 — Индексация документов

## Цель

Собрать локальный индекс корпуса документов: нарезать текст двумя способами,
посчитать эмбеддинги, сохранить метаданные и сравнить качество нарезки.

```text
corpus (md / code / text / pdf)
  ├─ fixed chunking ─────┐
  └─ structure chunking ─┴─→ embeddings → SQLite index
```

## Корпус

`Lesson 21/app/api/corpus/` — 3 источника, **526 019 символов**, примерно
**292 страницы**:

- `aipdlc_whitepaper.md` — полный PDF «AI-Disrupt PDLC»;
- `diasoft_sdlc.md` — статья «Современные циклы разработки ПО»;
- `qa_bible_intro.md` — вводные и ключевые страницы QA Bible.

Исходные URL: `aipdlc.ru/documents/ru/whitepaper_full_ru.pdf`, материал Диасофт
о SDLC/PDLC и `vladislaveremeev.gitbook.io/qa_bible`.

Загрузчик поддерживает `.md`, `.txt`, `.py` и `.pdf` (через `pypdf`).

## Две стратегии

| Стратегия | Как режет | Параметры |
|---|---|---|
| `fixed` | фиксированные окна по символам с перекрытием | 800 / overlap 100 |
| `structure` | заголовки Markdown, разделы и функции/классы кода; длинные секции — по абзацам | max 1200 |

Метаданные каждого чанка: `chunk_id`, `source`, `title`, `section`, `start`,
`end`, `size`, `kind`, `has_heading`.

## Эмбеддинги и хранение

- Локальный детерминированный эмбеддер: 384 измерения, хеширование слов,
  биграмм и character n-gram; внешний API не нужен.
- Два независимых SQLite-индекса:
  - `Lesson 21/app/data/index_fixed.sqlite3`
  - `Lesson 21/app/data/index_structure.sqlite3`
- Рядом сохраняются JSON-summary с параметрами и статистикой.
- Поиск — косинусная близость по выбранному индексу.

## Сравнение на текущем корпусе

| Метрика | fixed | structure |
|---|---:|---:|
| Чанков | 753 | 713 |
| Средний размер | 797.9 | 754.4 |
| Разрывы предложений | 719 | 255 |
| Разрывы функций | 0 | 0 |
| Разрывы списков/таблиц | 9 | 0 |
| Без контекста | 392 | 2 |

Структурная нарезка сохраняет заголовок/сигнатуру в каждом чанке и заметно
уменьшает разрывы, но даёт больше мелких секций.

## API

| Метод | Путь | Назначение |
|---|---|---|
| `GET` | `/api/health` | состояние индекса |
| `GET` | `/api/corpus` | документы и объём корпуса |
| `GET` | `/api/index/status` | оба индекса и их summary |
| `POST` | `/api/index/build` | пересобрать оба индекса |
| `GET` | `/api/comparison` | сравнение стратегий и примеры |
| `GET` | `/api/chunks` | чанки выбранной стратегии |
| `POST` | `/api/search` | поиск по эмбеддингам |

## Запуск

Общий UI: `http://localhost:8500`, раздел «Индексация документов (урок 21)».
API через шлюз: `http://localhost:8000/lesson-21/api/*`.

Изолированно:

```bash
docker compose -f "Lesson 21/app/docker-compose.yml" up -d --build
```

API `8021`, UI `8521`.

## Проверка

```bash
curl http://localhost:8021/api/index/status
curl http://localhost:8021/api/comparison
curl -X POST http://localhost:8021/api/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"оркестрация MCP","strategy":"structure","top_k":3}'
```

Тесты: **5 passed**. Проверяются объём корпуса, обе стратегии, метаданные,
сохранение двух индексов, сравнительные метрики и поиск.
