.PHONY: help install up down ingest ask app eval test lint fmt wipe status api web web-install web-dev web-build

help:
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

install: ## Install Python deps (editable, with dev extras)
	python -m pip install -e ".[dev]"

up: ## Start Neo4j + Qdrant via docker compose
	docker compose up -d
	@echo "Neo4j browser: http://localhost:7474 (neo4j / finagent-dev-pw)"
	@echo "Qdrant REST:   http://localhost:6333"

up-full: ## Start full stack: stores + api + web (needs .env w/ OPENAI_API_KEY)
	docker compose --profile app up -d --build
	@echo "Dashboard: http://localhost:3000"
	@echo "API docs:  http://localhost:8000/docs"

down: ## Stop containers (keeps volumes)
	docker compose --profile app down

seed: ## Load synthetic demo data into Neo4j + Qdrant (~$$0.001 in embeddings)
	finagent seed

ingest: ## Pull 10-K filings + parse + dual-store (uses .env TICKERS)
	finagent ingest

ask: ## Ask a one-off question (Q='your question')
	finagent ask "$(Q)"

app: ## Launch the Streamlit terminal UI
	streamlit run src/finagent/app/streamlit_app.py

api: ## Launch FastAPI service on :8000
	uvicorn finagent.api.main:app --reload --port 8000

web-install: ## Install web/ deps (pnpm preferred, npm fallback)
	cd web && (command -v pnpm >/dev/null && pnpm install || npm install)

web-dev: ## Launch Next.js dashboard on :3000 (needs API on :8000)
	cd web && (command -v pnpm >/dev/null && pnpm dev || npm run dev)

web-build: ## Production build of the Next.js dashboard
	cd web && (command -v pnpm >/dev/null && pnpm build || npm run build)

web: api web-dev ## Convenience: start both API and Next.js dev server (use two terminals)

eval: ## Run the curated eval set
	finagent eval

test: ## Run unit tests
	pytest -q

lint: ## Ruff lint + mypy
	ruff check src tests
	mypy src

fmt: ## Auto-format with ruff
	ruff format src tests
	ruff check --fix src tests

wipe: ## DANGER — wipe Neo4j + Qdrant
	finagent wipe --yes

status: ## Show config + connectivity
	finagent status
