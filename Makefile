PORT ?= 8000
MODE ?= all
BIN := .venv/bin

.PHONY: install playwright-install run web test lint frontend-build

install:
	uv sync --frozen

playwright-install:
	$(BIN)/playwright install chromium

run:
	$(BIN)/python main.py --mode $(MODE)

web:
	$(BIN)/uvicorn web_panel.main:app --host 127.0.0.1 --port $(PORT) --no-proxy-headers

test:
	$(BIN)/pytest

lint:
	$(BIN)/ruff check .

frontend-build:
	cd src/autograde-pro && npm ci && npx tsc --noEmit && npm run build
