.PHONY: install test eval guard-eval eval-local audit-verify offline ui dev package deploy mcp mcp-http

install:
	pip install -r backend/requirements-dev.txt
	cd frontend && npm ci

test:
	cd backend && python -m pytest -q

eval:
	cd backend && python -m evals.run_eval

guard-eval:  ## score the input guard on evals/guard_cases.jsonl
	cd backend && python -m evals.run_guard_eval

eval-local:  ## gold set on a local Ollama model: make eval-local MODEL=qwen2.5:7b
	cd backend && AGENT_MODE=local LOCAL_LLM_MODEL=$(or $(MODEL),qwen2.5:7b) python -m evals.run_eval

audit-verify:  ## check an audit log: make audit-verify LOG=backend/audit.jsonl
	cd backend && python -m app.audit verify $(abspath $(LOG))

offline:  ## agent + Ollama in Docker, model server with no internet (pull the model first, see docs/offline.md)
	docker compose -f docker-compose.offline.yml up --build

ui:
	cd frontend && npm run build

dev:  ## API on :8000 (serves the built UI too)
	cd backend && uvicorn app.api:app --reload --port 8000

package: ui  ## copy the built UI into the Lambda package
	rm -rf backend/static && cp -r frontend/dist backend/static

deploy: package
	sam build --use-container && sam deploy --guided

mcp:  ## MCP server over stdio (for Claude Desktop, Claude Code, VS Code)
	cd backend && python -m app.mcp_server

mcp-http:  ## MCP server over Streamable HTTP on http://127.0.0.1:8001/mcp
	cd backend && python -m app.mcp_server --http
