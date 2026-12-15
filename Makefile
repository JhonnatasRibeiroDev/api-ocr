.PHONY: up down migrate test lint format quality
up:
	docker compose --profile dev up --build -d
down:
	docker compose down
migrate:
	poetry run alembic upgrade head
test:
	poetry run pytest
lint:
	poetry run ruff check app alembic tests scripts
	poetry run ruff format --check app alembic tests scripts
	poetry run mypy app
	poetry run lint-imports --no-cache
format:
	poetry run ruff format app alembic tests scripts
quality:
	poetry run python scripts/quality.py
