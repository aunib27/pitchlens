# Backend image. Build from the repository root:
#   docker build -f backend/Dockerfile -t pitchlens-api .
FROM python:3.12-slim

# git: pitch-replay is installed straight from its GitHub repository.
RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_PROJECT_ENVIRONMENT=/app/.venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH=/app/.venv/bin:$PATH

# Dependencies first, from the lockfile, in their own layer: code changes
# do not reinstall them. --locked fails the build if uv.lock is stale.
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-install-project
COPY backend/src ./src
COPY backend/catalog.toml ./
RUN uv sync --locked

# Bake match data into the image so a fresh deploy always has matches.
#   METRICA=1        also import Metrica sample match 1 (whole match by default)
#   METRICA_END=600  stop after that many seconds; set it if the build machine
#                    runs short of memory (a full match peaks near 3 GB, ten
#                    minutes near 0.4 GB)
# Render passes service environment variables in as these build args.
ARG METRICA=0
ARG METRICA_END=
ENV PITCHLENS_DATA_DIR=/app/data
RUN pitchlens-preprocess synthetic --seconds 60 --data-dir /app/data \
    && if [ "$METRICA" = "1" ]; then \
         pitchlens-preprocess metrica --match-id 1 --data-dir /app/data \
           ${METRICA_END:+--end "$METRICA_END"}; \
       fi

RUN useradd --create-home app && chown -R app /app
USER app
EXPOSE 8000
CMD ["sh", "-c", "uvicorn pitchlens.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
