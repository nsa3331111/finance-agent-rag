# syntax=docker/dockerfile:1
# Three images from one file. All stages run as a non-root user.
#   default (last stage): API + built UI in one container. Render, AWS ECS (infra/aws) and the CI smoke test use it.
#     docker build -t finance-agent-rag .            docker run -p 8000:8000 finance-agent-rag
#   --target api: the API only.   --target web: the UI on nginx, proxying /api to the API.
#     docker compose up --build   (docker-compose.yml runs the two side by side)

# ---- 1. build the UI ----
FROM node:22-slim AS ui
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- 2. install Python dependencies once, into a virtualenv that later stages copy ----
FROM python:3.12-slim AS deps
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /venv
ENV PATH=/venv/bin:$PATH
WORKDIR /build
COPY backend/requirements.txt backend/requirements-azure.txt ./
RUN pip install -r requirements-azure.txt

# ---- 3. the API ----
FROM python:3.12-slim AS api
# Fixed IDs so volume ownership and Kubernetes runAsUser settings are predictable.
RUN groupadd --gid 10001 app && useradd --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app \
 && mkdir -p /data && chown app:app /data
COPY --from=deps /venv /venv
WORKDIR /app
COPY --chown=root:root backend/ ./
ENV PATH=/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    AGENT_MODE=mock RETRIEVER=bm25
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\",\"8000\")}/api/health', timeout=2)"]
# Render, Cloud Run and Container Apps pass the port in $PORT; 8000 otherwise.
CMD ["sh", "-c", "exec uvicorn app.api:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips=*"]

# ---- 4. the UI on nginx (unprivileged image: runs as uid 101, listens on 8080) ----
FROM nginxinc/nginx-unprivileged:1.27-alpine AS web
COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=ui /ui/dist /usr/share/nginx/html
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080/healthz"]

# ---- 5. default: API + UI in one container ----
FROM api AS app
COPY --from=ui --chown=root:root /ui/dist ./static
