# Backend image. Build from the repository root:
#   docker build -f backend/Dockerfile -t pitchlens-api .
#
# Two stages:
#   app    code and dependencies only (CI builds this: --target app)
#   serve  app + match data downloaded from the "data" release (the default)
#
# Match data is built by the Data workflow (.github/workflows/data.yml) on
# GitHub's runners, not here: a full match needs ~3 GB of memory and ~3 min.

FROM python:3.12-slim AS app

# git: pitch-replay is installed straight from its GitHub repository.
RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_PROJECT_ENVIRONMENT=/app/.venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH=/app/.venv/bin:$PATH \
    PITCHLENS_DATA_DIR=/app/data

# Dependencies first, from the lockfile, in their own layer: code changes
# do not reinstall them. --locked fails the build if uv.lock is stale.
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-install-project
COPY backend/src ./src
COPY backend/catalog.toml ./
RUN uv sync --locked

# The offline demo needs no download, so every image has at least one match.
RUN pitchlens-preprocess synthetic --seconds 60 --data-dir /app/data


FROM app AS serve

# Where the Data workflow publishes archives and manifest.json.
ARG DATA_RELEASE_URL=https://github.com/aunib27/pitchlens/releases/download/data

# ADD of a URL is re-downloaded on every build and compared by content, so a
# new manifest invalidates the cache and the fetch below runs again; an
# unchanged one reuses the cached layer. A missing manifest fails the build,
# and Render then keeps the previous version running.
ADD ${DATA_RELEASE_URL}/manifest.json /app/manifest.json
# Downloads every archive, checks size and SHA-256 against the manifest, and
# only then unpacks: a corrupt or altered download fails the build.
RUN pitchlens-data fetch --manifest /app/manifest.json --base-url "$DATA_RELEASE_URL" --data-dir /app/data

RUN useradd --create-home app && chown -R app /app
USER app
EXPOSE 8000
CMD ["sh", "-c", "uvicorn pitchlens.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
