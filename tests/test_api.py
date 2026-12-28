"""Tests unitaires de l'API FastAPI (auth, rate limit, /health, /ask, UI)."""

from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import app
from app.rag import RAGResponse, SourceCitation
from app.security import rate_limiter


def _override_settings() -> Settings:
    return Settings(
        app_password="secret-demo-password",
        rate_limit_per_minute=2,
        provider="gemini",
    )


def test_ui_contains_independence_disclaimer() -> None:
    client = TestClient(app)
    resp = client.get("/")
    assert resp.status_code == 200
    assert "Démo indépendante, non affiliée à la Ville de Longueuil" in resp.text
    assert "renseignement personnel" in resp.text


def test_health_endpoint(monkeypatch) -> None:
    app.dependency_overrides[get_settings] = _override_settings
    monkeypatch.setattr(
        "app.main.check_db_health",
        lambda _url: {"pgvector": True, "documents": 10, "chunks": 250},
    )
    try:
        client = TestClient(app)
        resp = client.get("/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["database"]["documents"] == 10
    finally:
        app.dependency_overrides.clear()


def test_stats_endpoint(monkeypatch) -> None:
    app.dependency_overrides[get_settings] = _override_settings
    monkeypatch.setattr(
        "app.main.get_query_stats",
        lambda _url: {
            "documents": 10,
            "chunks": 314,
            "total_queries": 12,
            "answers": 9,
            "refusals": 3,
            "refusal_rate_pct": 25.0,
            "median_latency_ms": 1720,
            "total_cost_usd": 0.0,
        },
    )
    try:
        client = TestClient(app)
        resp = client.get("/stats")
        assert resp.status_code == 200
        body = resp.json()
        assert body["total_queries"] == 12
        assert body["refusal_rate_pct"] == 25.0
    finally:
        app.dependency_overrides.clear()


def test_ask_requires_password_and_enforces_rate_limit(monkeypatch) -> None:
    rate_limiter.reset()
    app.dependency_overrides[get_settings] = _override_settings

    fake_resp = RAGResponse(
        status="answer",
        answer="La hauteur maximale est de 2 m (Fiche — Clôture, p. 1).",
        sources=[
            SourceCitation(
                document="Fiche — Clôture",
                version="Juillet 2025",
                date_telechargement="2026-12-27",
                url="https://www.longueuil.quebec",
                section_article="Normes applicables",
                page=1,
                similarity=0.88,
                excerpt="Hauteur maximale : 2 m du niveau du sol.",
            )
        ],
        passages=[],
        latency_ms=420,
        tokens_in=800,
        tokens_out=60,
        estimated_cost_usd=0.0,
        provider="gemini",
        model="gemini-3.5-flash-lite",
    )
    monkeypatch.setattr("app.main.answer_question", lambda *_a, **_kw: fake_resp)

    try:
        client = TestClient(app)
        # Sans mot de passe -> 401
        r0 = client.post("/ask", json={"question": "Hauteur maximale clôture ?"})
        assert r0.status_code == 401

        # Mauvais mot de passe -> 401
        r1 = client.post(
            "/ask",
            json={"question": "Hauteur maximale clôture ?"},
            headers={"X-App-Password": "wrong"},
        )
        assert r1.status_code == 401

        # 2 requêtes autorisées -> 200
        headers = {"X-App-Password": "secret-demo-password"}
        r2 = client.post("/ask", json={"question": "Hauteur maximale clôture ?"}, headers=headers)
        assert r2.status_code == 200
        assert r2.json()["status"] == "answer"
        assert r2.json()["sources"][0]["page"] == 1

        r3 = client.post("/ask", json={"question": "Permis clôture ?"}, headers=headers)
        assert r3.status_code == 200

        # 3e requête dans la minute -> 429
        r4 = client.post("/ask", json={"question": "Encore une question ?"}, headers=headers)
        assert r4.status_code == 429
    finally:
        app.dependency_overrides.clear()
        rate_limiter.reset()
