# Iran News: the API (FastAPI) and the built web app in one container, one
# process (a single Uvicorn worker, so there is one collector).
# Data (accounts, reports, archive) lives in /data, owned by UID 1000.
#
# Built by CI (ecolab/ci-templates, public-app.yml). The base images are Docker
# Hub names pinned by digest; packages come from the package repository given as
# build arguments (NPM_CONFIG_REGISTRY, PIP_INDEX_URL, PIP_TRUSTED_HOST).
ARG NODE_IMAGE=node:24.22.2-bookworm-slim@sha256:01d566e8d94d8c619591d78652babfccd3c6992a3dffa9ed5ab39e11cf6c70e9
ARG PYTHON_IMAGE=python:3.13.15-slim-bookworm@sha256:3e2de9c40ca4e3d73240059f9d48baff27908f10293e985a2f382a0378e6df4a

# --- the web app (web/dist) ------------------------------------------------------
FROM ${NODE_IMAGE} AS web
ARG NPM_CONFIG_REGISTRY
WORKDIR /build
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web ./web
RUN npm run build

# --- runtime ----------------------------------------------------------------------
FROM ${PYTHON_IMAGE}
ARG PIP_INDEX_URL PIP_TRUSTED_HOST PIP_DEFAULT_TIMEOUT=120
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock \
    && useradd -u 1000 -m irannews \
    && mkdir -p /data && chown irannews:irannews /data
COPY api ./api
COPY --from=web /build/web/dist ./web/dist
ENV NEWSREADER_DATA=/data
USER irannews
EXPOSE 8011
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8011/health', timeout=4).status == 200 else 1)"
# Behind a reverse proxy on the same host: trust its X-Forwarded-Proto/Host, so
# the app sees https and its own public origin (cookies, CSRF origin check).
CMD ["python", "-m", "uvicorn", "--app-dir", "api", "newsreader.main:create_app", "--factory", \
     "--host", "0.0.0.0", "--port", "8011", "--workers", "1", "--proxy-headers", "--forwarded-allow-ips=*"]
