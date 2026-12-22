.PHONY: install test eval ui dev package deploy mcp mcp-http

install:
	pip install -r backend/requirements-dev.txt
	cd frontend && npm ci

test:
	cd backend && python -m pytest -q

eval:
	cd backend && python -m evals.run_eval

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
