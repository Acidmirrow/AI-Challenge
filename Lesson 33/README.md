# Урок 33 · Мониторинг и агент-наблюдатель

Реализация находится в отдельном репозитории Personal Notion (backend, web, mobile,
deploy). В AI Challenge — описание на седьмой неделе: `shared_front/lesson33_page.py`.

- **Prometheus** разворачивается на том же VPS нативным бинарником вместе с сервисом
  (`deploy/native/start_monitoring.sh`, конфиг `deploy/native/monitoring/prometheus.yml.tmpl`).
- Каждый запрос к модели пишет служебные метрики в SQLite и `/metrics`: токены, расчётная
  стоимость, длительность, инструменты, ошибки, повторные запросы.
- Monitoring API (`/api/monitoring/summary|requests|errors|alerts|reports|status`) —
  единственный источник цифр для агента и панели мониторинга.
- Агент в чате получил инструменты `monitoring_summary`, `monitoring_requests`,
  `monitoring_errors`, `monitoring_alerts` и сам ходит в API за периодом.
- Фоновый watcher пишет сводку по расписанию и присылает тревоги при всплеске ошибок и
  превышении бюджета; канал — панель «Мониторинг» в приложении и опциональный webhook.

Подробности, API и проверки — в [описании урока](../../docs/lessons/lesson-33.md) и
README приложения Personal Notion. Отдельного API, порта и маршрута gateway у вкладки 33 нет.

**Статус:** урок окончен (2026-12-16). Мониторинг развёрнут на VPS и проверен
живьём; внешний webhook, реальный ребут VPS и плановый шестичасовой отчёт остаются
непроверенными вживую (см. ограничения в summary и описании урока).
