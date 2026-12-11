# syntax=docker/dockerfile:1.7
# FoodHub auth-service: registration, login, JWT (RS256) issuing
#
# Build context is the repository root, because the image also needs the shared library libs/common:
#   docker build -f services/auth-service/Dockerfile -t foodhub/auth-service:1.0.0 .
# Ignore rules for this image: services/auth-service/Dockerfile.dockerignore (BuildKit picks it up automatically).

ARG PYTHON_IMAGE=python:3.13-slim

# ---------------------------------------------------------------- stage 1: dependencies
FROM ${PYTHON_IMAGE} AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Third-party packages first: they change rarely, so this layer stays cached while the code
# below changes. The pip download cache lives in a BuildKit cache mount, never in the image.
COPY libs/common/requirements.txt /tmp/req/common.txt
COPY services/auth-service/requirements.txt /tmp/req/service.txt
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r /tmp/req/common.txt -r /tmp/req/service.txt

# Shared library code: a change here does not reinstall the packages above.
COPY libs/common /tmp/common
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --no-deps /tmp/common

# pip itself is not needed at runtime: drop it from the virtualenv (-12 MB per image).
RUN pip uninstall --yes --quiet pip

# ---------------------------------------------------------------- stage 2: runtime
FROM ${PYTHON_IMAGE} AS runtime

LABEL org.opencontainers.image.title="foodhub-auth-service" \
      org.opencontainers.image.description="FoodHub auth-service: registration, login, JWT (RS256) issuing" \
      org.opencontainers.image.version="1.0.0"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    SERVICE_NAME=auth-service

# Unprivileged user with a fixed numeric UID, so Kubernetes can enforce runAsNonRoot.
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app \
 # Compose keeps the generated JWT signing key in a volume here; Kubernetes mounts a Secret.
 && mkdir -p /data/keys && chown app:app /data/keys

# Only the virtualenv leaves the build stage: no pip cache, no build tools, no tests.
COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
# The code stays owned by root: the app user can read it but not modify it.
COPY services/auth-service/alembic.ini ./
COPY services/auth-service/migrations ./migrations
COPY services/auth-service/app ./app

USER 10001:10001

EXPOSE 8000

# Used by Docker / Compose. Kubernetes ignores HEALTHCHECK and uses livenessProbe / readinessProbe.
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=5 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"]

# Compose: apply DB migrations, then start the API (`exec` makes uvicorn PID 1, so it gets SIGTERM).
# Kubernetes runs `alembic upgrade head` in an init container and starts plain uvicorn instead.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn --factory app.main:create_app --host 0.0.0.0 --port 8000 --no-access-log --timeout-graceful-shutdown 20"]
