# Load Test Report

Дата прогона: `2026-03-15`

## Команда

```bash
.venv/bin/locust -f load_tests/locustfile.py --host=http://localhost:8000 --headless -u 10 -r 2 -t 20s --only-summary
```

## Результаты

| Endpoint | Requests | Fails | Avg, ms | Min, ms | Max, ms | req/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `GET /api/links/{short_code}` | 39 | 0 | 14 | 7 | 21 | 2.01 |
| `GET /api/links/{short_code}/stats` | 13 | 0 | 12 | 3 | 67 | 0.67 |
| `POST /api/links/shorten` | 36 | 0 | 24 | 10 | 81 | 1.85 |
| `Aggregated` | 88 | 0 | 18 | 3 | 81 | 4.53 |

## Вывод

- За короткий headless-прогон ошибок не возникло: `0% fail`.
- Повторные редиректы и запросы статистики обрабатывались стабильно.
- На этом сценарии сервис выдержал смешанную нагрузку из создания ссылок и повторных обращений к уже существующим alias.

Подробный сырой вывод Locust сохранен в `reports/load_test_output.txt`.
