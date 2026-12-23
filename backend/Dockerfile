# Backend image. Build from the repository root:
#   docker build -f backend/Dockerfile -t pitchlens-api .
FROM python:3.12-slim

# git: pitch-replay is installed straight from its GitHub repository.
RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app
COPY backend/pyproject.toml ./
COPY backend/src ./src
RUN uv pip install --system --no-cache .

# Bake the offline demo into the image so a fresh deploy always has a match.
# Pass --build-arg METRICA=1 to also import 10 minutes of Metrica game 1.
ARG METRICA=0
ENV PITCHLENS_DATA_DIR=/app/data
RUN pitchlens-preprocess synthetic --seconds 60 --data-dir /app/data \
    && if [ "$METRICA" = "1" ]; then \
         pitchlens-preprocess metrica --match-id 1 --end 600 --data-dir /app/data; \
       fi

RUN useradd --create-home app && chown -R app /app
USER app
EXPOSE 8000
CMD ["sh", "-c", "uvicorn pitchlens.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
