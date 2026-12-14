# Урок 31. Свой сервис с нуля: Personal Notion

## Идея

**Personal Notion** — единый AI-инбокс: входящий текст превращается в
Notion-подобную страницу с заголовком, summary, тегами, задачами и блоками
`heading / paragraph / task`.

## Разделение репозиториев

Приложение живёт отдельно от AI Challenge:

**https://github.com/Acidmirrow/Personal-Notion**

```text
Personal Notion/
├── backend/          # FastAPI + SQLite + AI-провайдер + pytest
├── web/              # Vite + React
├── mobile/           # Expo + React Native
├── packages/shared/  # общие типы и createInboxClient
├── deploy/native/    # restart.sh для VPS без Docker
└── .github/workflows/deploy.yml
```

В AI Challenge остаётся только вкладка **«Personal Notion — пайплайн (урок 31)»**
и локальный пульт `Lesson 31/portal_api`.

## Пульт урока 31

- `Синхронизировать Personal Notion` — commit + push изменений в
  `Acidmirrow/Personal-Notion` (`main`).
- `Раскатать Personal Notion на VPS` — запускает `deploy.yml` в Personal Notion
  и ждёт завершения.
- Пульт работает на `127.0.0.1:8131`, доступен через gateway `/lesson-31/api/*`.
- Возвращает только этапы/статусы/обобщённые ошибки; сырой вывод команд, пути,
  логины, токены и персональные данные не выводятся (R-023).

## Деплой Personal Notion

GitHub Actions workflow `deploy.yml`:

1. собирает web, mobile bundle и Linux-бинарник backend (PyInstaller);
2. по SSH копирует бинарник, `web/dist` и `deploy/native/`;
3. пишет server-side `.env` из Secrets;
4. запускает `restart.sh`: FastAPI на порту 8031, web и API в одном процессе,
   cron `@reboot`;
5. проверяет `/api/health`.

Secrets Personal Notion: `VPS_HOST`, `VPS_USER`, `VPS_SSH_KEY`, `VPS_PATH`,
`INBOX_PUBLIC_URL`, `INBOX_AI_BASE_URL`, `INBOX_AI_API_KEY`, `INBOX_AI_MODEL`.

## Проверка

- Personal Notion backend: **2 passed**.
- AI Challenge `portal_api`: **3 passed** (dry-run).
- Web production build и mobile Expo export проходят.
- На VPS: `/api/health` = `live`, web отдаётся с `/`, `POST /api/pages` создаёт страницу.

## AI-чат и авторизация Personal Notion

- Веб- и мобильный интерфейс закрыты логином и паролем; формы регистрации нет.
- В API добавлены `/api/auth/login`, `/api/auth/me`, `/api/auth/logout`; страницы и AI-чат требуют Bearer-токен или HttpOnly-cookie.
- Пароль хранится только как PBKDF2-SHA256 hash в server-side `.env` на VPS; сессия подписана HMAC.
- AI-чат доступен через `POST /api/chat`; модель жёстко зафиксирована: `deepseek-v4.1-flash` (поле `model` в запросе игнорируется).
- Ключ AI-провайдера, hash пароля и `APP_SESSION_SECRET` лежат только в `.env` на VPS (режим 600); в GitHub Secrets и клиенте их нет.
- Проверено на VPS: без логина `/api/pages` → 401, вход → 200, `/api/chat` → 200 с `model=deepseek-v4.1-flash`, регистрация → 405.

## Bootstrap с нуля одной командой

- Workflow Personal Notion публикует latest release с `ai-inbox-server`, `web.tar.gz`, `native.tar.gz`.
- На чистом VPS без Docker/Node/pip:
  `curl -fsSL https://raw.githubusercontent.com/Acidmirrow/Personal-Notion/main/deploy/native/bootstrap.sh | bash -s -- /path/server.env`
- `server.env` содержит только server-side секреты; скрипт скачивает release, раскладывает приложение в `~/ai-inbox`, запускает сервис и добавляет `@reboot` в crontab.
- Проверено на VPS в отдельном каталоге/порту 8032: bootstrap → health 200, login 200, AI-чат 200 с `deepseek-v4.1-flash`; тестовый экземпляр удалён, production на 8031 не затронут.

## Кнопка «Удалить и развернуть с нуля»

- Вкладка урока 31 в AI Challenge получила действие `rebuild` для Personal Notion.
- API пульта (`Lesson 31/portal_api`): этапы «Проверка VPS», «Остановка сервиса», «Удаление приложения», «Сборка и деплой», «Проверка health».
- Удаляется каталог приложения на VPS вместе с SQLite-базой; server-side `.env` бэкапится, возвращается в новый каталог с правами `600`, затем запускается workflow `deploy.yml`.
- UI показывает этапы в реальном времени; VPS-настройки хранятся только в gitignored `.env` пульта.
- Проверено через UI на живом VPS: полное удаление, деплой, health 200, login/chat 200, cron `@reboot` восстановлен (1 строка).

## Мобильный фронт (эмуляция)

- В Personal Notion добавлен отдельный мобильный фронт `web/mobile.html` + `MobileApp.tsx`.
- В веб-интерфейсе есть вкладки «Веб-фронт» и «Мобильный фронт · эмуляция»; вкладка показывает мобильную сборку в телефонной рамке через iframe.
- Оба фронта используют один `@ai-inbox/shared` и один backend API (`/api/auth`, `/api/pages`, `/api/chat`); проверено локально на одном backend: логин, список страниц, создание заметки и AI-чат.
- `npm run build:web` собирает `web/dist/index.html` и `web/dist/mobile.html`.

## История AI-чата между фронтами

- Backend хранит сообщения чата в SQLite (`chat_messages`) и отдаёт `GET /api/chat/history`; `POST /api/chat` сохраняет пару user/assistant и использует общую историю как контекст.
- Веб-фронт, мобильный фронт `/mobile.html` и Expo-приложение загружают историю после входа и опрашивают её каждые 4 секунды.
- Проверено локально на одном backend: сообщение из веб-фронта появилось в мобильном, сообщение из мобильного — в веб-фронте.
