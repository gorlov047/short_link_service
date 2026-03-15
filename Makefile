PROJECT_NAME=short_link

.PHONY: up down rebuild logs ps test coverage loadtest compile

up:
	docker compose up --build -d

down:
	docker compose down

rebuild:
	docker compose up --build -d --force-recreate

logs:
	docker compose logs -f api

ps:
	docker compose ps

test:
	pytest tests -v

coverage:
	pytest tests --cov=app --cov-report=term-missing --cov-report=html:reports/htmlcov --cov-report=xml:reports/coverage.xml | tee reports/coverage_report.txt

loadtest:
	locust -f load_tests/locustfile.py --host=http://localhost:8000

compile:
	python3 -m compileall app
