"""Gestion de la connexion PostgreSQL + pgvector et maintenance des journaux."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row

from app.config import get_settings

SQL_INIT_PATH = Path(__file__).parent / "sql" / "init.sql"


@contextmanager
def get_connection(database_url: str | None = None) -> Iterator[psycopg.Connection]:
    """Ouvre une connexion PostgreSQL configurée avec pgvector et dict_row."""
    url = database_url or get_settings().database_url
    conn = psycopg.connect(url, row_factory=dict_row)
    try:
        try:
            register_vector(conn)
        except psycopg.ProgrammingError:
            # L'extension vector peut ne pas encore exister avant init_schema()
            pass
        yield conn
    finally:
        conn.close()


def init_schema(database_url: str | None = None) -> None:
    """Applique app/sql/init.sql de façon idempotente."""
    sql = SQL_INIT_PATH.read_text(encoding="utf-8")
    url = database_url or get_settings().database_url
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute(sql)


def purge_old_query_logs(days: int | None = None, database_url: str | None = None) -> int:
    """Supprime les journaux plus anciens que `days` jours (défaut : 30 jours)."""
    retention = days if days is not None else get_settings().log_retention_days
    with get_connection(database_url) as conn:
        cur = conn.execute(
            "DELETE FROM query_logs WHERE created_at < NOW() - (%s || ' days')::interval",
            (retention,),
        )
        conn.commit()
        return cur.rowcount or 0


def check_db_health(database_url: str | None = None) -> dict[str, int | bool]:
    """Vérifie que PostgreSQL, pgvector et les tables principales répondent."""
    with get_connection(database_url) as conn:
        ext = conn.execute(
            "SELECT 1 AS ok FROM pg_extension WHERE extname = 'vector'"
        ).fetchone()
        docs = conn.execute("SELECT COUNT(*) AS n FROM documents").fetchone()
        chunks = conn.execute("SELECT COUNT(*) AS n FROM chunks").fetchone()
    return {
        "pgvector": bool(ext),
        "documents": int(docs["n"]) if docs else 0,
        "chunks": int(chunks["n"]) if chunks else 0,
    }


def get_query_stats(database_url: str | None = None) -> dict[str, int | float]:
    """Retourne des métriques agrégées (sans aucune donnée personnelle) pour le tableau de bord."""
    with get_connection(database_url) as conn:
        docs = conn.execute("SELECT COUNT(*) AS n FROM documents").fetchone()
        chunks = conn.execute("SELECT COUNT(*) AS n FROM chunks").fetchone()
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total,
                COUNT(*) FILTER (WHERE statut = 'answer') AS answers,
                COUNT(*) FILTER (WHERE statut = 'refusal') AS refusals,
                COALESCE(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY duree_ms), 0) AS median_ms,
                COALESCE(SUM(cout_usd_estime), 0) AS total_cost_usd
            FROM query_logs
            """
        ).fetchone()

    total = int(row["total"]) if row else 0
    answers = int(row["answers"]) if row else 0
    refusals = int(row["refusals"]) if row else 0
    refusal_rate = round((refusals / total) * 100.0, 1) if total > 0 else 0.0
    return {
        "documents": int(docs["n"]) if docs else 0,
        "chunks": int(chunks["n"]) if chunks else 0,
        "total_queries": total,
        "answers": answers,
        "refusals": refusals,
        "refusal_rate_pct": refusal_rate,
        "median_latency_ms": int(round(float(row["median_ms"]))) if row else 0,
        "total_cost_usd": round(float(row["total_cost_usd"]), 6) if row else 0.0,
    }
