.PHONY: dev doctor migrate seed test test-e2e test-full-stack lint format api web compose-up compose-down urls open-web

dev: compose-up

doctor:
	uv run --package rag-scaffolding-api rag-scaffold doctor

migrate:
	uv run --package rag-scaffolding-api rag-scaffold migrate --local

seed:
	uv run --package rag-scaffolding-api rag-scaffold seed --email "$${EMAIL:-owner@example.com}"

compose-up:
	docker compose up --build -d

compose-down:
	docker compose down

urls:
	@wsl_ip=$$(hostname -I | awk '{print $$1}'); \
	echo "Web (localhost): http://localhost:3000"; \
	echo "Web (WSL):       http://$$wsl_ip:3000"; \
	echo "API docs:       http://$$wsl_ip:8000/api/v1/docs"

open-web:
	@url="http://$$(hostname -I | awk '{print $$1}'):3000"; \
	if command -v powershell.exe >/dev/null 2>&1; then \
		powershell.exe -NoProfile -Command "Start-Process '$$url'"; \
	else \
		echo "Open $$url"; \
	fi

api:
	cd apps/api && uv run uvicorn rag_scaffolding.main:app --reload --port 8000

web:
	cd apps/web && npm run dev

test:
	cd apps/api && uv run pytest
	cd apps/web && npm test

test-e2e:
	cd apps/web && npm run test:e2e

test-full-stack:
	./tools/test-full-stack.sh

lint:
	cd apps/api && uv run ruff check src tests integration && uv run mypy src
	cd apps/web && npm run lint && npm run typecheck

format:
	cd apps/api && uv run ruff format src tests integration
	cd apps/web && npm run format
