.PHONY: dev worker migrate test test-unit test-replay test-contract test-integration test-live cli rules-check fixtures lint typecheck clean install

install:
	pip install -e ".[dev]"

dev:
	docker compose -f docker-compose.dev.yml up -d
	uvicorn app.main:app --reload --port 8000

worker:
	python -m app.workers.extraction_worker

migrate:
	alembic upgrade head

test:
	pytest tests/unit tests/replay -m "not live and not integration" -v

test-unit:
	pytest tests/unit -v

test-replay:
	pytest tests/replay -v

test-contract:
	pytest tests/contract -v

test-integration:
	pytest tests/integration -v

test-live:
	pytest -m live -v

lint:
	ruff check app/ tests/

typecheck:
	mypy app/

rules-check:
	streck-qc rules check

# Example: make cli ARGS="extract tests/fixtures/01_clean_match/po.pdf tests/fixtures/01_clean_match/coc.pdf"
cli:
	python -m app.cli $(ARGS)

fixtures:
	@ls -1 tests/fixtures/

clean:
	rm -rf out/ .pytest_cache/ .ruff_cache/ .mypy_cache/
	find . -type d -name __pycache__ -exec rm -rf {} +
