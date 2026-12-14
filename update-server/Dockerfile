# syntax=docker/dockerfile:1.7
# DevKubbe güncelleme sunucusu: küçük, kullanıcı verisi tutmayan servis (Faz 83).
# Yerel deneme: docker compose up --build   (update-server klasöründe)
# Coolify: bu depoda "Base Directory" = /update-server, derleme türü Docker Compose.

ARG PYTHON_IMAGE=python:3.13-slim-bookworm
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.12

FROM ${UV_IMAGE} AS uv

FROM ${PYTHON_IMAGE} AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /build
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --python /usr/local/bin/python3.13
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable --python /usr/local/bin/python3.13

FROM ${PYTHON_IMAGE} AS test
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /build
COPY pyproject.toml uv.lock ./
COPY src ./src
COPY tests ./tests
RUN uv sync --frozen --python /usr/local/bin/python3.13
CMD ["/app/.venv/bin/python", "-m", "pytest", "-q", "-p", "no:cacheprovider"]

FROM ${PYTHON_IMAGE} AS runtime
LABEL org.opencontainers.image.title="DevKubbe güncelleme sunucusu"
RUN groupadd --system --gid 10001 upd \
 && useradd --system --uid 10001 --gid upd --home-dir /srv/updates --no-create-home --shell /usr/sbin/nologin upd \
 && mkdir -p /srv/updates && chown upd:upd /srv/updates
COPY --from=build /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UPDATE_DATA_DIR=/srv/updates \
    UPDATE_PORT=8080
USER upd
WORKDIR /srv/updates
VOLUME ["/srv/updates"]
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/saglik', timeout=4)"]
ENTRYPOINT ["python", "-m", "devkubbe_updates"]
