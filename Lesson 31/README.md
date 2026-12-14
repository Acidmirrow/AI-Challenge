# Урок 31 — пульт Personal Notion

Приложение **Personal Notion** вынесено в отдельный репозиторий:
**https://github.com/Acidmirrow/Personal-Notion**

Код приложения (backend, web, mobile, shared, native deploy) живёт только там.
В AI Challenge остаётся вкладка **«Personal Notion — пайплайн (урок 31)»** и
локальный API пульта `Lesson 31/portal_api`.

## Что делает вкладка

На порту `8500` открывается страница с двумя кнопками:

1. **«Синхронизировать Personal Notion»** — `git add` → commit → push в
   `Acidmirrow/Personal-Notion` (`main`).
2. **«Раскатать Personal Notion на VPS»** — запускает workflow `deploy.yml`
   в репозитории Personal Notion и ждёт результата.

Пульт работает на хосте: `127.0.0.1:8131`, общий фронт ходит через gateway
`/lesson-31/api/*`.

```bash
cd "Lesson 31/portal_api"
./run.sh                # http://127.0.0.1:8131
.venv/bin/python -m pytest -q   # 3 passed
```

Переменные пульта:

- `PERSONAL_NOTION_REPO` — путь к локальному клону Personal Notion
  (по умолчанию соседний каталог `Personal Notion`);
- `PIPELINE_GITHUB_REPO` — `Acidmirrow/Personal-Notion`;
- `PIPELINE_WORKFLOW` — `deploy.yml`;
- `PIPELINE_BRANCH` — `main`;
- `PIPELINE_DRY_RUN=1` — тестовый режим без commit/push/workflow.

## Безопасность

Пульт возвращает только этапы, статусы и обобщённые ошибки. Сырой вывод
git/gh, пути, логины, токены и персональные данные не выводятся (R-023).

## Деплой приложения

Инструкции по сборке и нативному деплою на VPS без Docker находятся в
README репозитория Personal Notion.

## Полное пересоздание Personal Notion

Во вкладке урока 31 есть кнопка **«Удалить и развернуть с нуля»** (`action: rebuild`).
Она работает только с приложением Personal Notion и показывает этапы в реальном времени:

1. Проверка VPS по SSH.
2. Остановка `ai-inbox-server`.
3. Удаление каталога `/var/www/ai/data/ai-inbox` (включая SQLite-базу); server-side `.env` сохраняется и возвращается с правами `600`.
4. Запуск GitHub Actions workflow `deploy.yml` Personal Notion и ожидание завершения.
5. Проверка `http://127.0.0.1:8031/api/health`.

Настройки VPS для пульта лежат в `Lesson 31/portal_api/.env` (gitignored):
`PERSONAL_NOTION_VPS_HOST`, `PERSONAL_NOTION_VPS_USER`, `PERSONAL_NOTION_SSH_PORT`,
`PERSONAL_NOTION_VPS_PORT`, `PERSONAL_NOTION_VPS_PATH`, `PERSONAL_NOTION_SSH_KEY`,
`PERSONAL_NOTION_PUBLIC_URL`. В UI, логах и ответах API эти значения и секреты не выводятся.
