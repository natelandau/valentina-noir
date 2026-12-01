# ============================================================
# Stage 1: Builder - install dependencies and compile
# ============================================================
FROM ghcr.io/astral-sh/uv:0.13.11-python3.13-trixie-slim@sha256:0d5be3897ce6466cace2b84cc82f594118b06b781a31d562473d5be92b805715 AS builder

# Build-time system deps for native extensions (numpy, argon2)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libc6-dev \
    && rm -rf /var/lib/apt/lists/*

ENV UV_COMPILE_BYTECODE=1

WORKDIR /app

# Install dependencies first (cached unless lock/pyproject changes)
COPY uv.lock pyproject.toml README.md LICENSE ./
RUN uv sync --locked --no-dev --no-cache --no-install-project

# Install the project itself
COPY src/ ./src/
RUN uv sync --locked --no-dev --no-cache

# ============================================================
# Stage 2: Builder-dev - add the dev dependency group for local stacks
# ============================================================
FROM builder AS builder-dev

RUN uv sync --locked --group dev --no-cache

# ============================================================
# Stage 3: Base - runtime OS layers shared by dev and runtime
# ============================================================
FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS base

# Runtime-only system deps
# Install PGDG apt repo to get postgresql-client-18 (Debian trixie ships v17,
# which is incompatible with a Postgres 18 server used by the backup task)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl ca-certificates tini tzdata gosu libargon2-1 gnupg \
    && install -d /usr/share/postgresql-common/pgdg \
    && curl -fsSL --retry 5 --retry-all-errors https://www.postgresql.org/media/keys/ACCC4CF8.asc \
        -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc \
    && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt trixie-pgdg main" \
        > /etc/apt/sources.list.d/pgdg.list \
    && apt-get update && apt-get install -y --no-install-recommends postgresql-client-18 \
    && rm -rf /var/lib/apt/lists/*

# Timezone
ENV TZ=Etc/UTC
RUN ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ >/etc/timezone

# Create default app user
RUN groupadd --gid 1000 appuser \
    && useradd --uid 1000 --gid appuser --shell /bin/bash --create-home appuser

WORKDIR /app

ENV PATH="/app/.venv/bin:$PATH"

# OCI labels (placed after stable layers to avoid cache busting)
LABEL org.opencontainers.image.source=https://github.com/natelandau/valentina-noir
LABEL org.opencontainers.image.description="Valentina Noir"
LABEL org.opencontainers.image.licenses=MIT
LABEL org.opencontainers.image.url=https://github.com/natelandau/valentina-noir
LABEL org.opencontainers.image.title="Valentina Noir"

ENTRYPOINT ["tini", "--"]

# ============================================================
# Stage 4: Dev - local Compose stacks
# ============================================================
# Compose runs this stage as the host user and bind-mounts src/ and scripts/ over the copies
# below, so files the app writes stay owned by the developer. The copies let the image start
# without the mounts.
FROM base AS dev

# An arbitrary host UID has no home directory in the image
ENV HOME=/tmp

COPY --from=builder-dev /app/.venv .venv
COPY src/ ./src/
COPY scripts/devenv/dev_entry.sh ./scripts/devenv/dev_entry.sh
RUN chmod +x scripts/devenv/dev_entry.sh

CMD ["scripts/devenv/dev_entry.sh"]

# ============================================================
# Stage 5: Runtime - lean production image (the default target, so it must stay last)
# ============================================================
FROM base AS runtime

# PUID/PGID defaults (overridden at runtime via env vars)
ENV PUID=1000
ENV PGID=1000

# Copy the built venv from builder
COPY --from=builder /app/.venv .venv

# Copy source and the docker entrypoint only.
# Dev-only scripts (populate_dev_db.py, dev_data/) are intentionally excluded from the image.
COPY src/ ./src/
COPY scripts/docker_entry.sh ./scripts/docker_entry.sh
RUN chmod +x scripts/docker_entry.sh

CMD ["scripts/docker_entry.sh"]
