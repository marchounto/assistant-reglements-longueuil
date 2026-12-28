"""API FastAPI pour l'assistant règlements Longueuil (GET /health, POST /ask, UI /)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.config import Settings, get_settings
from app.db import check_db_health, get_query_stats, purge_old_query_logs
from app.rag import answer_question
from app.security import verify_access

STATIC_INDEX = Path(__file__).parent / "static" / "index.html"


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Purge les journaux de plus de 30 jours au démarrage si la base est joignable."""
    try:
        purge_old_query_logs()
    except Exception:
        pass
    yield


app = FastAPI(
    title="Assistant Règlements — Longueuil (Démo)",
    description=(
        "Démo indépendante d'assistant RAG sourcé sur les permis de rénovation résidentielle "
        "(Ville de Longueuil). Ne constitue pas un avis juridique."
    ),
    version="0.1.0",
    lifespan=lifespan,
)


class AskRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=600)


class SourceOut(BaseModel):
    document: str
    version: str
    date_telechargement: str
    url: str
    section_article: str
    page: int
    similarity: float
    excerpt: str


class AskResponse(BaseModel):
    status: str
    answer: str
    sources: list[SourceOut]
    passages: list[SourceOut]
    latency_ms: int
    tokens_in: int
    tokens_out: int
    estimated_cost_usd: float
    provider: str
    model: str
    refusal_reason: str | None = None


@app.get("/", include_in_schema=False)
def serve_ui() -> FileResponse:
    return FileResponse(STATIC_INDEX, media_type="text/html; charset=utf-8")


@app.get("/health")
def health(settings: Annotated[Settings, Depends(get_settings)]) -> dict:
    try:
        db = check_db_health(settings.database_url)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Base de données indisponible : {exc}",
        ) from exc
    return {
        "status": "ok",
        "provider": settings.provider,
        "database": db,
    }


@app.get("/stats")
def stats(settings: Annotated[Settings, Depends(get_settings)]) -> dict:
    """Métriques agrégées en direct (aucune donnée personnelle exposée)."""
    try:
        metrics = get_query_stats(settings.database_url)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Statistiques indisponibles : {exc}",
        ) from exc
    return {
        "provider": settings.provider,
        "hybrid_search": settings.use_hybrid_search,
        "similarity_threshold": settings.similarity_threshold,
        **metrics,
    }


@app.post("/ask", response_model=AskResponse, dependencies=[Depends(verify_access)])
def ask(
    payload: AskRequest,
    settings: Annotated[Settings, Depends(get_settings)],
) -> AskResponse:
    question = payload.question.strip()
    if len(question) < 3:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Veuillez saisir une question d'au moins 3 caractères.",
        )

    res = answer_question(question, settings=settings, log_to_db=True)
    return AskResponse(
        status=res.status,
        answer=res.answer,
        sources=[SourceOut(**asdict(s)) for s in res.sources],
        passages=[SourceOut(**asdict(p)) for p in res.passages],
        latency_ms=res.latency_ms,
        tokens_in=res.tokens_in,
        tokens_out=res.tokens_out,
        estimated_cost_usd=res.estimated_cost_usd,
        provider=res.provider,
        model=res.model,
        refusal_reason=res.refusal_reason,
    )
