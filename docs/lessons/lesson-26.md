# Урок 26 — Запуск локальной LLM и бюджет железа

## Что реализовано

`Lesson 26/app/` — отдельное FastAPI + Streamlit-приложение для локальной LLM
через LM Studio.

- LM Studio запускается на macOS и слушает OpenAI-совместимый API
  `http://127.0.0.1:1234/v1`.
- API урока из Docker подключается к нему через `host.docker.internal`.
- Проверяются: доступность `/v1/models`, три запроса разной сложности, короткий
  и длинный промпт.
- Замеры на хосте сохраняются в `data/measurements.json`:
  размер весов, RAM, первый/повторный запуск, токены/с, контексты и границы.

## Запуск

```bash
~/.lmstudio/bin/lms server start
~/.lmstudio/bin/lms load qwen/qwen3.5-4b --context-length 4096 -y
python3 "Lesson 26/app/scripts/measure.py"
cd "Lesson 26/app"
docker compose up -d --build
```

- Изолированно: UI `8526`, API `8026`.
- В общем стеке: вкладка «Локальная LLM и бюджет железа (урок 26)» и
  `/lesson-26/api/*`.

## API

| Метод | Путь | Назначение |
|---|---|---|
| GET | `/api/health` | LM Studio, модели, доступность |
| GET | `/api/models` | список моделей |
| GET | `/api/prompts` | три запроса |
| POST | `/api/chat` | один запрос к локальной модели |
| POST | `/api/benchmark/three` | три запроса |
| POST | `/api/benchmark` | три запроса + короткий/длинный |
| GET | `/api/measurements` | сохранённые хост-замеры |

## Проверка

- Тесты: **6 passed**.
- UI и API работают в изолированном и общем стеке.

## Результаты

MacBook Pro M4 Pro, 24 ГБ unified memory, LM Studio:

| Проверка | Значение |
|---|---:|
| Qwen3.5-4B MLX 4bit на диске | 2.85 ГБ (3.06 ГБ в `lms ls`) |
| Первый запуск | 8.57 с |
| Повторный запуск | 6.20 с |
| RAM во время генерации | 3.9–4.2 ГБ |
| P1 / P2 / P3 | 106.7 / 47.6 / 42.5 ток/с |
| P1 / P2 / P3 по времени | 0.127 / 2.47 / 5.98 с |
| Короткий / длинный промпт | 25 / 1884 prompt-токена |
| Контексты 2K…262K | все загрузились |
| 27B / 16 ГБ | не загрузилась: insufficient system resources |

Все три запроса вернули содержательный ответ. Для Qwen3.5-4B используется
native `/api/v1/chat` с `reasoning: "off"`: OpenAI-compatible endpoint оставлял
весь бюджет в `reasoning_content`, а `content` был пустым. Контекст до 262144
токенов загружается; выше не проверялось. 27B-модель — жёсткая граница железа,
она не проходит resource guardrail LM Studio.

