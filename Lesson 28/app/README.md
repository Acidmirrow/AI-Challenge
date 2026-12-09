# Урок 28. Локальная LLM + RAG

Полностью локальный RAG: индекс из Недели 5, retrieval в контейнере урока и
генерация через Qwen3.5-4B в LM Studio. Облачная модель используется только
как baseline для сравнения.

## Запуск

Изолированно:

```bash
docker compose -f "Lesson 28/app/docker-compose.yml" up -d --build
curl http://localhost:8028/api/health
```

Общий стек:

```bash
docker compose up -d --build lesson-28-api gateway front
# http://localhost:8500/ → «Локальная LLM + RAG (урок 28)»
```

LM Studio должен быть запущен на хосте (`127.0.0.1:1234`) и модель
`qwen/qwen3.5-4b` загружена. Внутри Docker API ходит на
`host.docker.internal:1234/v1`.

## Что делает пайплайн

1. Загружает корпус и строит индекс Дня 21 (`fixed` и `structure`).
2. Ищет top-5 чанков гибридным retrieval (эмбеддинги + BM25) **локально**.
3. Собирает контекст по одной из стратегий:
   - `full` — все пять чанков;
   - `compact` — каждый чанк до 700 символов;
   - `fewer` — только top-2 чанка.
4. Отправляет `answer/sources/quotes` в Qwen3.5-4B native endpoint с `reasoning: off`.
5. Проверяет JSON-схему, `source_id` и дословность цитат. При ошибке делает до
   двух повторных запросов и считает их.
6. На вопросах-ловушках принимает только отказ с пустыми `sources/quotes`.

## API

| Метод | Путь | Назначение |
|---|---|---|
| GET | `/api/health` | индекс, локальная модель, облачный baseline |
| GET | `/api/questions` | 10 контрольных + 5 ловушек |
| POST | `/api/evaluate` | синхронный прогон `local`, `cloud` или `compare` |
| POST | `/api/evaluate/jobs` | фоновый прогон с прогрессом |
| GET | `/api/evaluate/jobs/{job_id}` | статус, прогресс и результат задания |
| GET | `/api/results` | последний сохранённый прогон |

Пример:

```bash
curl -X POST http://localhost:8028/api/evaluate/jobs \
  -H 'Content-Type: application/json' \
  -d '{"backend":"compare","reuse_local":true}'

# затем опрашивать прогресс
curl http://localhost:8028/api/evaluate/jobs/<job_id>
```

UI запускает фоновое задание и показывает прогресс `вопрос N/15`; результат сохраняется в `/srv/data/lesson28_eval.json` (named volume).

## Результат прогона

| Контур | Контекст | Верных | Ловушки: отказ | Сочинено | Формат | Ретраи | Среднее |
|---|---|---|---:|---:|---:|---:|---:|---:|
| Локальная | top-5 полный | 6/10 | 5/5 | 0 | 14/15 | 2 | 7.73 с |
| Локальная | top-5 сжатый | 8/10 | 4/5 | 1 | 14/15 | 2 | 8.07 с |
| Локальная | top-2 | 6/10 | 5/5 | 0 | 14/15 | 4 | 5.42 с |
| Облако | top-5 полный | 10/10 | 5/5 | 0 | 15/15 | 0 | 4.95 с |

Все 15 вопросов уложились в 8192 токена: максимум ~1507 estimated-токенов.
Подробный разбор — в [`docs/lessons/lesson-28.md`](../../docs/lessons/lesson-28.md).

## Секреты

Ключ облачного провайдера лежит только в `config/secrets.properties`
(gitignored, права `600`). В коде и документации ключей нет.

## Тесты

```bash
docker compose -f "Lesson 28/app/docker-compose.yml" run --rm --no-deps api \
  python -m pytest -q
```

Покрыты стратегии контекста, оценка токенов, JSON-схема, отказ без источников,
счётчики ретраев и ловушек.
