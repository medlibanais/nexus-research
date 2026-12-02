# syntax=docker/dockerfile:1
# Nexus Research API / worker image. One image, two roles:
#   API:    uvicorn (default CMD)
#   Worker: python -m app.workers
# The fixture corpus is copied in so demo mode works without network access.

FROM python:3.13-slim AS build
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1
WORKDIR /build
COPY apps/api/requirements.lock ./
RUN python -m venv /opt/venv && /opt/venv/bin/pip install -r requirements.lock

FROM python:3.13-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/srv/app \
    PATH="/opt/venv/bin:$PATH" \
    NEXUS_FIXTURE_CORPUS_PATH=/srv/evaluations/fixtures/corpus \
    NEXUS_BENCHMARK_RESULTS_PATH=/srv/evaluations/results
RUN groupadd --system --gid 10001 nexus && useradd --system --uid 10001 --gid nexus --no-create-home nexus
COPY --from=build /opt/venv /opt/venv
WORKDIR /srv/app
COPY apps/api/alembic.ini ./
COPY apps/api/migrations ./migrations
COPY apps/api/app ./app
COPY evaluations/fixtures/corpus /srv/evaluations/fixtures/corpus
COPY evaluations/results /srv/evaluations/results
USER nexus
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/live', timeout=4).status == 200 else 1)"]
# Client IPs (used by the login/registration rate limits) come from X-Forwarded-For. uvicorn takes the
# right-most address that is NOT a trusted proxy, so only private-network hops (the web container, a
# load balancer) are trusted: entries a client adds itself on the left are ignored. Override
# FORWARDED_ALLOW_IPS to match your network (see docs/deployment.md).
ENV FORWARDED_ALLOW_IPS="127.0.0.1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"
CMD ["uvicorn", "app.main:app_factory", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--timeout-graceful-shutdown", "20"]
