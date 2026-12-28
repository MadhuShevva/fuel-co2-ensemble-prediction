# One image = the whole product: the API, the built web app and the serving models.
#   docker compose up --build                        (personal install: sign-in is a name, no passwords; see docker-compose.yml and docs/DEPLOY.md)
#   docker build -t fuelprint .                      (public build: Supabase sign-in; pass VITE_* build args, see docker-compose.supabase.yml)
# The serving models (Models/serving, about 9 MB) are committed to git, so a plain clone builds with nothing else to download.
# Stage 1: build the web app. Only PUBLIC settings may be passed here (they end up in files the browser downloads).
FROM node:22-slim AS web
WORKDIR /w/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
ARG VITE_SUPABASE_URL=""
ARG VITE_SUPABASE_ANON_KEY=""
ARG VITE_AUTH_MODE="supabase"
ENV VITE_SUPABASE_URL=$VITE_SUPABASE_URL VITE_SUPABASE_ANON_KEY=$VITE_SUPABASE_ANON_KEY VITE_AUTH_MODE=$VITE_AUTH_MODE
RUN npm run build

# Stage 2: the Python runtime.
FROM python:3.13-slim AS runtime
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends libgomp1 curl && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY constraints-stage2.txt pyproject.toml README.md ./
COPY src ./src
COPY backend ./backend
RUN pip install --no-cache-dir -c constraints-stage2.txt ".[explain,stage2,postgres]"
COPY Models/serving ./Models/serving
COPY --from=web /w/frontend/dist ./frontend/dist
COPY scripts/check_no_service_key.py ./scripts/check_no_service_key.py
# the build fails if a service-role key ended up in a file the browser would download
RUN python scripts/check_no_service_key.py frontend/dist
# A person who runs the container is not root, and the only place it writes is /data.
RUN useradd --create-home --uid 10001 app && mkdir /data && chown app /data
USER app
ENV PYTHONPATH=/app/src:/app/backend PYTHONUNBUFFERED=1 ENVIRONMENT=production \
    FUELCO2_WEB_DIST=/app/frontend/dist FUELCO2_DATA_DIR=/data FUELCO2_SERVING_DIR=/app/Models/serving \
    PORT=8000
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 CMD curl -fsS "http://localhost:${PORT}/api/v1/health" || exit 1
CMD ["sh", "-c", "exec python -m uvicorn fuelco2_api.app:app_factory --factory --host 0.0.0.0 --port ${PORT} --no-access-log"]
