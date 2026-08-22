FROM python:3.11-slim-bookworm@sha256:2e32f7d302adc1c37428355c1e646897c0c53f4fd60b6a551245fb90ee129f91 AS builder

WORKDIR /app
RUN python -m pip install --no-cache-dir uv==0.12.5

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-default-groups --no-install-project

COPY src/ src/
RUN uv sync --frozen --no-default-groups --no-editable

FROM python:3.11-slim-bookworm@sha256:2e32f7d302adc1c37428355c1e646897c0c53f4fd60b6a551245fb90ee129f91

RUN groupadd --system bunson && useradd --system --gid bunson --home-dir /app bunson
WORKDIR /app
COPY --from=builder --chown=bunson:bunson /app/.venv /app/.venv

USER bunson
EXPOSE 8000
CMD ["/app/.venv/bin/uvicorn", "bunson.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
