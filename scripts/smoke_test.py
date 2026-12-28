"""Smoke test Phase 0 : vérifie PostgreSQL + pgvector et le fournisseur IA actif."""

import sys

from rich.console import Console

from app.config import get_settings
from app.db import check_db_health, init_schema
from app.providers import get_embedding_provider, get_llm_provider

console = Console()


def main() -> int:
    settings = get_settings()
    console.rule("[bold cyan]Smoke test — Assistant Règlements Longueuil")
    console.print(f"Fournisseur actif : [bold]{settings.provider}[/bold]")

    # 1. Vérification PostgreSQL + pgvector
    try:
        init_schema()
        health = check_db_health()
        console.print(
            f"[green]OK[/green] PostgreSQL + pgvector : "
            f"extension={health['pgvector']}, documents={health['documents']}, "
            f"chunks={health['chunks']}"
        )
    except Exception as exc:
        console.print(f"[red]ERREUR PostgreSQL[/red] : {exc}")
        console.print("Lancez d'abord : [bold]docker compose up -d[/bold]")
        return 1

    # 2. Vérification Embedding + LLM
    try:
        embedder = get_embedding_provider(settings)
        vec = embedder.embed_query("Me faut-il un permis pour installer une clôture à Longueuil ?")
        console.print(
            f"[green]OK[/green] Embedding ({embedder.model_name}) : "
            f"dimension={len(vec)} (attendu: {settings.embedding_dimensions})"
        )
        assert len(vec) == settings.embedding_dimensions

        llm = get_llm_provider(settings)
        res = llm.generate(
            system_prompt="Tu es un assistant de test. Réponds en une phrase courte en français.",
            user_prompt="Confirme que la connexion fonctionne.",
            max_tokens=80,
        )
        console.print(f"[green]OK[/green] LLM ({res.model}) : {res.text}")
        console.print(
            f"    Jetons : in={res.tokens_in}, out={res.tokens_out}, "
            f"coût estimé=${res.estimated_cost_usd:.6f}"
        )
    except ValueError as exc:
        console.print(f"[yellow]ATTENTION[/yellow] : {exc}")
        return 2
    except Exception as exc:
        console.print(f"[red]ERREUR fournisseur IA[/red] : {exc}")
        return 1

    console.print("[bold green]Smoke test Phase 0 réussi ![/bold green]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
