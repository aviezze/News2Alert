FROM python:3.12-slim
ARG TARGETARCH
# On slow connections: long waits, retries, and downloads that survive a failed build.
ENV UV_HTTP_TIMEOUT=600 UV_CONCURRENT_DOWNLOADS=3 UV_LINK_MODE=copy PIP_DEFAULT_TIMEOUT=300 PIP_RETRIES=10 PIP_DISABLE_PIP_VERSION_CHECK=1
# uv is fetched by its direct address. Its version list on PyPI is large and can time out.
RUN --mount=type=cache,target=/root/.cache/pip \
    if [ "$TARGETARCH" = "arm64" ]; then pip install uv==0.11.32; \
    else pip install "uv @ https://files.pythonhosted.org/packages/90/b0/114463d056b6b328d45557001e848b8ab15539bd8f4fa7a457ccb83e2b5d/uv-0.11.32-py3-none-manylinux_2_17_x86_64.manylinux2014_x86_64.whl#sha256=3da76cd4e2697de30928b8a8524bd39183ac1e08cb7e72833807c022b7cba6c4"; fi \
    && useradd --create-home app
# LightGBM needs this small library.
RUN apt-get -o Acquire::Retries=10 update && apt-get -o Acquire::Retries=10 install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-editable \
    && mkdir -p data/recorded data/models && chown -R app data
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
USER app
CMD ["news2alert", "api", "--host", "0.0.0.0"]
