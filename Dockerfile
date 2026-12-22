# The small version for a free host such as Render: everything in one container. GO-LIVE.md explains it.
# The full version uses docker-compose.yml instead.
FROM node:22-slim AS pages
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend ./
COPY backend/src/news2alert/market/instruments.csv /shares.csv
ENV NEXT_TELEMETRY_DISABLED=1 PAGES_ONLY=/shares.csv
RUN npm run build

FROM caddy:2 AS caddy

FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends redis-server libgomp1 && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir uv==0.11.32 && useradd --create-home app
# Translated once here. Otherwise every start does it again, which takes most of a minute on a slow processor.
ENV UV_COMPILE_BYTECODE=1
RUN python -m compileall -q -x site-packages "$(python -c 'import sysconfig; print(sysconfig.get_path("stdlib"))')" || true
COPY --from=caddy /usr/bin/caddy /usr/local/bin/caddy
WORKDIR /app
# The large tone models do not fit, so their libraries stay out.
ENV LEAVE_OUT="--no-install-package onnxruntime --no-install-package tokenizers"
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --no-cache $LEAVE_OUT
COPY backend/src ./src
RUN uv sync --frozen --no-dev --no-editable --no-cache $LEAVE_OUT && mkdir -p data/recorded data/models && chown -R app data
COPY --from=pages /app/out /pages
COPY deploy/Caddyfile deploy/small.caddy /etc/caddy/
COPY deploy/start-small.sh /start-small.sh
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
USER app
CMD ["bash", "/start-small.sh"]
