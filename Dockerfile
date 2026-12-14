# syntax=docker/dockerfile:1.7
# PCC sunucusu: Python çekirdeği (sunucu kipi) + web arayüzü tek imajda.
# Yerel deneme : docker compose -f docker-compose.yml -f docker-compose.yerel.yml up --build
# Testler      : docker build --target test -t pcc-test . && docker run --rm pcc-test
# Kurulum ve güvenlik notları: docs/deploy/sunucu-kurulumu.md

ARG PYTHON_IMAGE=python:3.13-slim-bookworm
ARG NODE_IMAGE=node:24-bookworm-slim
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.12

FROM ${UV_IMAGE} AS uv

# --- 1) Web arayüzü (Vite derlemesi; masaüstü uygulamasıyla aynı kaynak) ---------------------------------
FROM ${NODE_IMAGE} AS web
WORKDIR /src
RUN corepack enable
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps/desktop/package.json apps/desktop/
RUN pnpm install --frozen-lockfile --filter desktop
COPY apps/desktop apps/desktop
RUN pnpm --filter desktop build

# --- 2) Çekirdek bağımlılıkları ve paketi (sanal ortam) --------------------------------------------------
FROM ${PYTHON_IMAGE} AS core
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /build
COPY core/pyproject.toml core/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --python /usr/local/bin/python3.13
COPY core/src ./src
RUN uv sync --frozen --no-dev --no-editable --python /usr/local/bin/python3.13

# --- 3) Testler (Linux'ta çekirdek test paketi; imaja girmez) ---------------------------------------------
FROM core AS test
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
RUN uv sync --frozen --python /usr/local/bin/python3.13
COPY core/tests ./tests
ENV PATH=/app/.venv/bin:$PATH
CMD ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider"]

# --- 4) Çalışan imaj ------------------------------------------------------------------------------------
FROM ${PYTHON_IMAGE} AS runtime
LABEL org.opencontainers.image.title="DevKubbe (sunucu)" \
      org.opencontainers.image.description="PCC merkezi sunucusu: giriş + 2FA, web arayüzü, yerel ajan iş kuyruğu"
# git: sunucuda git izleme (Faz 43) — GitHub'dan salt-okunur fetch; belirteç ortam değişkeniyle verilir.
# tini: PID 1 olarak sahipsiz kalan alt süreçleri (git'in arka plana ayrılan torunları) toplar. Yoksa pcc-core PID 1
# olur, zombiler birikir ve süreç sınırı (pids_limit) dolunca sunucu iş parçacığı açamaz: istekler 500, sağlık
# denetimi başarısız, vekil 404/502 döner (2026-11-19: 256 sınırın 242'si zombi git).
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates tini \
 && rm -rf /var/lib/apt/lists/*
RUN groupadd --system --gid 10001 pcc \
 && useradd --system --uid 10001 --gid pcc --home-dir /srv/pcc --no-create-home --shell /usr/sbin/nologin pcc \
 && mkdir -p /srv/pcc && chown pcc:pcc /srv/pcc && chmod 700 /srv/pcc
COPY --from=core /app/.venv /app/.venv
COPY --from=web /src/apps/desktop/dist /app/web
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PCC_MODE=server \
    PCC_DATA_DIR=/srv/pcc \
    PCC_PORT=8080
# Tarayıcı erişimi varsayılan olarak KAPALI (yalnız masaüstü uygulaması). Web arayüzü imajda durur ama yalnız
# PCC_WEB_DIR=/app/web verilirse sunulur (yerel deneme: docker-compose.yerel.yml).
USER pcc
WORKDIR /srv/pcc
VOLUME ["/srv/pcc"]
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/health/live', timeout=4)"]
ENTRYPOINT ["/usr/bin/tini", "--", "pcc-core"]
