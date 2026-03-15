# Short Link Service

Асинхронный API-сервис сокращения ссылок на `FastAPI` с `PostgreSQL`, `Redis`, регистрацией пользователей, аналитикой, кастомными alias и автоматической очисткой истекших ссылок.

## Репозиторий

Проект готов к загрузке на GitHub:

- приложение лежит в `app/`;
- инфраструктура запускается через `docker compose`;
- шаблон конфигурации находится в `.env.example`;
- локальный `.env` не должен попадать в репозиторий;
- автотесты лежат в `tests/`;
- нагрузочные сценарии лежат в `load_tests/`.

## Что реализовано

- `POST /api/links/shorten` создает короткую ссылку, поддерживает `custom_alias` и `expires_at`.
- `GET /api/links/{short_code}` выполняет редирект на оригинальный URL.
- `PUT /api/links/{short_code}` обновляет оригинальный URL.
- `DELETE /api/links/{short_code}` удаляет ссылку.
- `GET /api/links/{short_code}/stats` показывает статистику.
- `GET /api/links/search?original_url=...` ищет ссылки по исходному URL.
- `POST /api/auth/register` и `POST /api/auth/login` реализуют регистрацию и авторизацию.
- `GET /api/links/{short_code}/details` возвращает подробную информацию о ссылке.
- `GET /api/links/expired/history` показывает историю истекших и автоматически удаленных ссылок.
- `POST /api/links/cleanup/stale` удаляет неиспользуемые ссылки старше `N` дней.
- `GET /api/links/popular` возвращает самые популярные ссылки.

## Дополнительные функции

1. Автоматическая очистка неиспользуемых ссылок старше `N` дней.
2. История истекших и удаленных по неактивности ссылок.

## Кэширование

`Redis` используется для:

- кэширования редиректов;
- кэширования статистики по ссылкам.

При обновлении и удалении ссылки связанный кэш сбрасывается.

## Быстрый запуск

1. Создайте `.env`:

```bash
cp .env.example .env
```

2. Запустите сервисы:

```bash
docker compose up --build
```

3. Откройте документацию:

- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

## Примеры запросов

### Регистрация

```bash
curl -X POST http://localhost:8000/api/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"user@example.com","password":"strongpass123"}'
```

### Логин

```bash
curl -X POST http://localhost:8000/api/auth/login \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "username=user@example.com&password=strongpass123"
```

### Создание короткой ссылки

```bash
curl -X POST http://localhost:8000/api/links/shorten \
  -H "Content-Type: application/json" \
  -d '{"original_url":"https://example.com/very/long/path","custom_alias":"demo123","expires_at":"2026-12-31T23:59:00Z"}'
```

### Создание ссылки от авторизованного пользователя

```bash
curl -X POST http://localhost:8000/api/links/shorten \
  -H "Authorization: Bearer <TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{"original_url":"https://example.com/private"}'
```

### Обновление ссылки

```bash
curl -X PUT http://localhost:8000/api/links/demo123 \
  -H "Authorization: Bearer <TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{"original_url":"https://example.com/new-target"}'
```

### Получение статистики

```bash
curl http://localhost:8000/api/links/demo123/stats
```

### Поиск по оригинальному URL

```bash
curl "http://localhost:8000/api/links/search?original_url=https://example.com/private"
```

## Структура БД

- `users`: пользователи сервиса.
- `links`: активные короткие ссылки и их статистика.
- `expired_links`: архив удаленных по сроку жизни или неактивности ссылок.

## Структура проекта

```text
app/
  api/        # роуты и зависимости FastAPI
  core/       # настройки и безопасность
  db/         # подключение к PostgreSQL и Redis
  models/     # SQLAlchemy модели
  schemas/    # Pydantic схемы
  services/   # кэш и бизнес-логика
tests/        # unit и functional тесты
load_tests/   # locust-сценарии
```

## Тестирование

### Запуск тестов

```bash
python3 -m pip install -r requirements-dev.txt
pytest tests -v
```

### Проверка покрытия

```bash
pytest tests --cov=app --cov-report=term-missing --cov-report=html:reports/htmlcov --cov-report=xml:reports/coverage.xml
```

После команды будет создан HTML-отчет в `reports/htmlcov/index.html`.
Текстовая сводка последнего прогона лежит в `reports/coverage_report.txt`.

### Нагрузочное тестирование

```bash
locust -f load_tests/locustfile.py --host=http://localhost:8000
```

Подробности и пример headless-запуска описаны в `load_tests/README.md`.
Краткий отчет по одному из прогонов сохранен в `reports/load_test_report.md`.