# Image légère Python 3.12 + uv pour déploiement gratuit (Render, Fly.io, Cloud Run)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy

WORKDIR /app

# Installe uv depuis l'image officielle
COPY --from=ghcr.io/astral-sh/uv:0.6.14 /uv /uvx /bin/

# Installe d'abord les dépendances Python (cache Docker)
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

# Copie uniquement le code nécessaire au runtime (jamais data/raw/*.pdf ni .env)
COPY app ./app
COPY ingest ./ingest

# Utilisateur non-root
RUN useradd --create-home appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# Compatible avec le port dynamique injecté par Render / Fly.io / Cloud Run ($PORT)
CMD ["sh", "-c", "exec .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
