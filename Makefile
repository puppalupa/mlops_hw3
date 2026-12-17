CONFIG ?= baseline
CASES ?= eval
export CONFIG CASES
export GIT_COMMIT := $(shell git rev-parse --short HEAD)

up:
	docker compose up -d --build --wait

health:
	curl -s http://localhost:8080/health/full

seed:
	docker compose exec -T domain python -m domain.seed
	docker compose exec -T app python -m app.seed

test:
	docker compose --profile test up -d --build mock-llm app-test
	docker compose exec -T domain python -m domain.seed
	docker compose --profile test run --rm tests
	docker compose --profile test stop mock-llm app-test

eval:
	docker compose up -d --wait app
	docker compose --profile tools run --rm tools python -m evals.run_eval

load:
	docker compose up -d --wait app
	docker compose --profile tools run --rm tools python -m evals.load

demo:
	docker compose --profile tools run --rm tools python -m evals.demo

down:
	docker compose --profile "*" down
