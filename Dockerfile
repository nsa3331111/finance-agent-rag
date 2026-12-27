# One container for Azure Container Apps (or any container host): the API, the built UI, and the agent.
# Build: docker build -t finance-agent-rag .   Run: docker run -p 8000:8000 finance-agent-rag

FROM node:22-slim AS ui
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt backend/requirements-azure.txt ./
RUN pip install --no-cache-dir -r requirements-azure.txt
COPY backend/ ./
COPY --from=ui /ui/dist ./static
RUN useradd --create-home appuser && mkdir -p /data && chown appuser /data
USER appuser
ENV AGENT_MODE=mock RETRIEVER=bm25 PYTHONUNBUFFERED=1
EXPOSE 8000
# Render, Cloud Run and Container Apps pass the port in $PORT; 8000 otherwise.
CMD ["sh", "-c", "exec uvicorn app.api:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips=*"]
