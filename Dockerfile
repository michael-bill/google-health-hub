FROM node:24-slim AS frontend
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --ignore-scripts --no-fund --no-audit
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 MCP_HOST=0.0.0.0 MCP_PORT=8767 HEALTH_WEB_DIR=/app/web
WORKDIR /app
COPY pyproject.toml README.md ./
COPY backend ./backend
RUN pip install --no-cache-dir . \
    && useradd --uid 10001 --create-home health \
    && mkdir -p /app/data \
    && chown health:health /app/data
COPY --from=frontend /web/dist /app/web
USER health
EXPOSE 8767
CMD ["google-health-hub", "serve", "--transport", "http"]
