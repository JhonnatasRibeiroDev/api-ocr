# syntax=docker/dockerfile:1.7
# Imagem da API. NÃO contém motores OCR: só o que o processo HTTP precisa.

ARG PYTHON_VERSION=3.12
ARG UV_VERSION=0.13.15

FROM python:${PYTHON_VERSION}-slim AS builder
ARG UV_VERSION
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_PYTHON_DOWNLOADS=never
RUN pip install --no-cache-dir "uv==${UV_VERSION}"
WORKDIR /srv
# Camada de dependências separada do código: só é refeita quando o lockfile muda.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,id=ocr-api-uv,target=/root/.cache/uv,sharing=private \
    uv sync --frozen --no-dev --no-install-project

FROM python:${PYTHON_VERSION}-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/srv/.venv/bin:$PATH"
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app
WORKDIR /srv
COPY --from=builder /srv/.venv /srv/.venv
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
# O volume nomeado herda dono e permissão desta pasta na primeira montagem.
RUN mkdir -p /data/storage/.incoming && chown -R app:app /data && chmod 700 /data/storage
USER app
EXPOSE 8000
# --no-access-log: o log de acesso é emitido pelo middleware, com request_id.
# --factory: sem efeitos colaterais no import do módulo.
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--timeout-graceful-shutdown", "25"]
