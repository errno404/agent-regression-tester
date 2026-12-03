.PHONY: setup test lint web e2e check serve docker
setup:   ; uv sync && cd web && npm ci
test:    ; uv run pytest --cov=agent_regression_tester --cov=incident_agent --cov-report=term
lint:    ; uv run ruff check . && uv run ruff format --check . && cd web && npm run typecheck && npm run lint
web:     ; cd web && npm test && npm run build
e2e:     web ; cd web && npm run e2e
check:   lint test web e2e
serve:   web ; uv run art serve
docker:  ; docker build -t agent-regression-tester .
