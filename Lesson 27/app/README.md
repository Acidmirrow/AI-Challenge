# Урок 27 — Интеграция локальной LLM в приложение

Отдельное веб-приложение `Lesson 27/app/`: чат с **локальной** Qwen3.5-4B
через LM Studio. Приложение не отправляет запросы в облачные модели.

## Запуск

```bash
~/.lmstudio/bin/lms server start
~/.lmstudio/bin/lms load qwen/qwen3.5-4b --context-length 8192 -y

cd "Lesson 27/app"
docker compose up -d --build
```

- изолированно: UI `http://localhost:8527`, API `http://localhost:8027`;
- в общем стеке: вкладка «Интеграция локальной LLM (урок 27)», API
  `/lesson-27/api/*`.

## Что умеет приложение

UI не блокирует Streamlit на всё время генерации: API запускает задание,
а фронт опрашивает его состояние и может нажать «Остановить».

- показывает состояние LM Studio и выбранную модель;
- загружает/выгружает модель через native API LM Studio;
- отправляет запрос и читает ответ **потоком SSE**;
- отображает `model_load.*`, `prompt_processing.*`, `message.delta` и `chat.end`;
- ведёт один активный generation на `session_id`;
- второй запрос получает `409 generation_in_progress`;
- кнопка «Остановить» и закрытие клиента останавливают stream;
- при ошибке/обрыве сохраняет уже полученный текст и показывает ошибку.

## API

- `GET /api/health`
- `GET /api/models`
- `POST /api/model/load` / `POST /api/model/unload`
- `POST /api/chat/stream` — SSE
- `POST /api/chat/jobs` — фоновое задание для UI
- `GET /api/chat/jobs/{session_id}` — состояние и накопленный текст
- `POST /api/chat/jobs/{session_id}/cancel` — остановить задание
- `POST /api/chat/cancel`
- `GET /api/generation`
- `POST /api/chat` — одиночный ответ без потока

## Проверка отказов

- модель не запущена: `/api/health` → `local.reachable=false`, UI показывает
  команду запуска;
- не хватает памяти: `POST /api/model/load` возвращает текст ошибки LM Studio;
- обрыв: тестовая кнопка «Проверить обрыв» отправляет
  `simulate_failure_after`, UI получает частичный текст и `event: error`.

## CLI

```bash
python3 "Lesson 27/app/scripts/chat_cli.py" "Объясни, что такое health-check"
```

CLI печатает `message.delta` по мере генерации; `Ctrl+C` останавливает чтение.

Тесты: **6 passed**.
