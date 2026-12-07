# Урок 26 — Запуск локальной LLM и бюджет железа

Отдельное приложение `Lesson 26/app/`: подключается к LM Studio по
OpenAI-совместимому HTTP API, отправляет три запроса разной сложности и
показывает замеры загрузки, RAM, токенов в секунду и границы контекста.

## Запуск

На macOS:

```bash
~/.lmstudio/bin/lms server start
~/.lmstudio/bin/lms load qwen/qwen3.5-4b --context-length 4096 -y
```

Приложение:

```bash
cd "Lesson 26/app"
docker compose up -d --build
```

- изолированно: UI `http://localhost:8526`, API `http://localhost:8026`;
- в общем стеке: вкладка «Локальная LLM и бюджет железа (урок 26)», API
  `http://localhost:8000/lesson-26/api/*`.

API из Docker обращается к LM Studio через
`host.docker.internal:1234/v1`; ключ не нужен.

## Замеры

```bash
python3 "Lesson 26/app/scripts/measure.py"
```

Скрипт создаёт `Lesson 26/app/data/measurements.json`: железо, размеры моделей,
первый/повторный запуск, три запроса, короткий/длинный промпт, контексты
2K…64K и попытку загрузки 27B-модели. API читает этот файл через `/srv/data`.

## API

- `GET /api/health` — LM Studio и список моделей
- `GET /api/models`
- `GET /api/prompts`
- `POST /api/chat` — один запрос
- `POST /api/benchmark/three` — три запроса
- `POST /api/benchmark` — три запроса + короткий/длинный
- `GET /api/measurements`

Тесты: **6 passed**.

## Результаты

Прогон на MacBook Pro M4 Pro, 24 ГБ unified memory:

| Проверка | Значение |
|---|---:|
| Модель | Qwen3.5-4B MLX 4bit |
| Размер на диске | 2.85 ГБ (`lms ls`: 3.06 ГБ) |
| Первый запуск | 8.57 с |
| Повторный запуск | 6.20 с |
| RAM во время генерации | 3.9–4.2 ГБ |
| P1 «столица Франции» | 0.127 с, 4 токена, 106.7 ток/с |
| P2 «SDLC vs PDLC» | 2.47 с, 111 токенов, 47.6 ток/с |
| P3 «план бюджета памяти» | 5.98 с, 237 токенов, 42.5 ток/с |
| Короткий промпт | 25 prompt-токенов, 7.13 с, 39.2 ток/с |
| Длинный промпт | 1884 prompt-токена, 5.94 с, 48.9 ток/с |
| Контексты 2K…262K | все загрузились, 151–193 ток/с на коротком ответе |
| 27B / 16 ГБ | **не загрузилась**: insufficient system resources |

27B-модель занимает 16.08 ГБ только весами и не проходит resource guardrail
LM Studio на 24 ГБ. Граница контекста на проверенном диапазоне не достигнута:
262144 токена — максимум текущей конфигурации; выше не проверялось.

Первые ответы 4B после `reasoning: off` идут через native `/api/v1/chat`;
OpenAI-compatible endpoint у этой модели оставлял весь бюджет в
`reasoning_content`.

