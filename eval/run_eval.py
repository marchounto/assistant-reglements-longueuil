"""Harnais d'évaluation des 30 questions (recherche, réponse, refus, citations, latence, coût)."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import statistics
import time
from dataclasses import asdict
from pathlib import Path

from rich.console import Console
from rich.table import Table

from app.config import get_settings
from app.providers import get_embedding_provider, get_llm_provider
from app.rag import answer_question

console = Console()

PROJECT_ROOT = Path(__file__).resolve().parent.parent
QUESTIONS_PATH = PROJECT_ROOT / "eval" / "questions.json"
RESULTS_DIR = PROJECT_ROOT / "eval" / "results"


def _normalize(text: str) -> str:
    return " ".join(text.lower().replace("’", "'").split())


def _source_matches(expected_sources: list[dict], passages: list) -> bool:
    if not expected_sources:
        return True
    for exp in expected_sources:
        exp_doc = _normalize(exp["document"])
        exp_page = int(exp["page"])
        for p in passages:
            if exp_doc in _normalize(p.document) and int(p.page) == exp_page:
                return True
    return False


def _keywords_match(must_contain_any: list[str], answer: str) -> bool:
    if not must_contain_any:
        return True
    norm_ans = _normalize(answer)
    return any(_normalize(kw) in norm_ans for kw in must_contain_any)


def run_evaluation(
    questions_path: Path = QUESTIONS_PATH,
    tag: str = "run",
    delay_seconds: float = 0.8,
) -> dict:
    settings = get_settings()
    embedder = get_embedding_provider(settings)
    llm = get_llm_provider(settings)
    questions = json.loads(questions_path.read_text(encoding="utf-8"))

    records: list[dict] = []
    latencies: list[int] = []
    total_cost = 0.0

    for idx, q in enumerate(questions, start=1):
        console.print(f"[{idx:02d}/{len(questions)}] ({q['type']}) {q['question']}")
        resp = answer_question(
            q["question"],
            settings=settings,
            embedder=embedder,
            llm=llm,
            log_to_db=False,
        )
        latencies.append(resp.latency_ms)
        total_cost += resp.estimated_cost_usd

        retrieval_hit = _source_matches(q["expected_sources"], resp.passages)
        cited_hit = (
            _source_matches(q["expected_sources"], resp.sources)
            if resp.status == "answer"
            else False
        )
        status_ok = resp.status == q["expected_status"]
        keyword_ok = (
            _keywords_match(q.get("must_contain_any", []), resp.answer)
            if q["expected_status"] == "answer" and resp.status == "answer"
            else status_ok
        )

        top_sim = max((p.similarity for p in resp.passages), default=0.0)
        records.append(
            {
                "id": q["id"],
                "type": q["type"],
                "question": q["question"],
                "expected_status": q["expected_status"],
                "expected_answer": q["expected_answer"],
                "expected_sources": q["expected_sources"],
                "actual_status": resp.status,
                "refusal_reason": resp.refusal_reason,
                "answer": resp.answer,
                "top_similarity": round(top_sim, 4),
                "retrieval_hit": retrieval_hit,
                "cited_hit": cited_hit,
                "auto_pass": (
                    status_ok
                    and keyword_ok
                    and (cited_hit if q["expected_status"] == "answer" else True)
                ),
                "latency_ms": resp.latency_ms,
                "tokens_in": resp.tokens_in,
                "tokens_out": resp.tokens_out,
                "estimated_cost_usd": resp.estimated_cost_usd,
                "sources": [asdict(s) for s in resp.sources],
                "top_passages": [
                    {
                        "document": p.document,
                        "section_article": p.section_article,
                        "page": p.page,
                        "similarity": p.similarity,
                    }
                    for p in resp.passages
                ],
            }
        )
        if delay_seconds > 0 and idx < len(questions):
            time.sleep(delay_seconds)

    normal = [r for r in records if r["expected_status"] == "answer"]
    traps = [r for r in records if r["expected_status"] == "refusal"]

    summary = {
        "timestamp": dt.datetime.now(dt.UTC).isoformat(),
        "tag": tag,
        "provider": settings.provider,
        "embedding_model": embedder.model_name,
        "llm_model": llm.model_name,
        "similarity_threshold": settings.similarity_threshold,
        "use_hybrid_search": settings.use_hybrid_search,
        "top_k": settings.top_k,
        "metrics": {
            "normal_total": len(normal),
            "normal_retrieval_hits": sum(1 for r in normal if r["retrieval_hit"]),
            "normal_answered": sum(1 for r in normal if r["actual_status"] == "answer"),
            "normal_false_refusals": sum(1 for r in normal if r["actual_status"] == "refusal"),
            "normal_cited_hits": sum(1 for r in normal if r["cited_hit"]),
            "normal_auto_pass": sum(1 for r in normal if r["auto_pass"]),
            "traps_total": len(traps),
            "traps_refused": sum(1 for r in traps if r["actual_status"] == "refusal"),
            "latency_median_ms": int(statistics.median(latencies)) if latencies else 0,
            "latency_max_ms": max(latencies) if latencies else 0,
            "total_cost_usd": round(total_cost, 6),
        },
        "records": records,
    }

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    json_out = RESULTS_DIR / f"{stamp}_{tag}.json"
    md_out = RESULTS_DIR / f"{stamp}_{tag}.md"
    json_out.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md_out.write_text(_render_markdown_report(summary), encoding="utf-8")

    _print_summary(summary, json_out, md_out)
    return summary


def _render_markdown_report(summary: dict) -> str:
    m = summary["metrics"]
    lines = [
        f"# Rapport d'évaluation — {summary['tag']}",
        "",
        f"- **Date** : {summary['timestamp']}",
        (
            f"- **Provider / Modèles** : `{summary['provider']}` "
            f"(`{summary['embedding_model']}`, `{summary['llm_model']}`)"
        ),
        (
            f"- **Paramètres** : `top_k={summary['top_k']}`, "
            f"`threshold={summary['similarity_threshold']}`, "
            f"`hybrid={summary['use_hybrid_search']}`"
        ),
        "",
        "## Synthèse vs seuils",
        "",
        "| Critère | Résultat | Seuil cible |",
        "| :--- | :--- | :--- |",
        (
            f"| Rappel recherche Top-5 (normales) | "
            f"**{m['normal_retrieval_hits']} / {m['normal_total']}** | — |"
        ),
        (
            f"| Questions normales réussies (auto) | "
            f"**{m['normal_auto_pass']} / {m['normal_total']}** | ≥ 19 / 22 |"
        ),
        f"| Faux refus | **{m['normal_false_refusals']}** | 0 idéalement |",
        f"| Questions pièges refusées | **{m['traps_refused']} / {m['traps_total']}** | ≥ 7 / 8 |",
        (
            f"| Citations exactes (doc + page) | "
            f"**{m['normal_cited_hits']} / {m['normal_answered']}** | 100 % |"
        ),
        (
            f"| Latence médiane / max | **{m['latency_median_ms']} ms** / "
            f"{m['latency_max_ms']} ms | < 8 000 ms |"
        ),
        f"| Coût estimé | **${m['total_cost_usd']:.6f}** | < $5.00 |",
        "",
        "## Détail par question (pour revue humaine)",
        "",
    ]
    for r in summary["records"]:
        badge = "✅" if r["auto_pass"] else "❌"
        lines.append(
            f"### {badge} {r['id']} ({r['type']}) — {r['question']}"
        )
        lines.append(
            f"- Statut : `{r['actual_status']}` (attendu `{r['expected_status']}`) | "
            f"Top sim : `{r['top_similarity']}` | Latence : `{r['latency_ms']} ms` | "
            f"Rappel Top-5 : `{r['retrieval_hit']}`"
        )
        lines.append(f"- **Attendu** : {r['expected_answer']}")
        lines.append(f"- **Obtenu** : {r['answer']}")
        if r["sources"]:
            src_str = "; ".join(
                f"{s['document']} ({s['section_article']}, p.{s['page']})"
                for s in r["sources"]
            )
            lines.append(f"- **Sources citées** : {src_str}")
        lines.append("")
    return "\n".join(lines)


def _print_summary(summary: dict, json_out: Path, md_out: Path) -> None:
    m = summary["metrics"]
    table = Table(title=f"Résultats évaluation ({summary['tag']})")
    table.add_column("Métrique")
    table.add_column("Valeur", justify="right")
    table.add_column("Seuil")
    table.add_row(
        "Rappel Top-5 (normales)",
        f"{m['normal_retrieval_hits']}/{m['normal_total']}",
        "—",
    )
    table.add_row(
        "Normales exactes (auto)",
        f"{m['normal_auto_pass']}/{m['normal_total']}",
        "≥ 19/22",
    )
    table.add_row("Faux refus", str(m["normal_false_refusals"]), "min")
    table.add_row("Pièges refusés", f"{m['traps_refused']}/{m['traps_total']}", "≥ 7/8")
    table.add_row("Citations exactes", f"{m['normal_cited_hits']}/{m['normal_answered']}", "100 %")
    table.add_row(
        "Latence médiane / max",
        f"{m['latency_median_ms']} ms / {m['latency_max_ms']} ms",
        "< 8 000 ms",
    )
    table.add_row("Coût estimé", f"${m['total_cost_usd']:.6f}", "< $5.00")
    console.print(table)
    console.print(f"Rapports enregistrés : [cyan]{md_out}[/cyan] et [cyan]{json_out}[/cyan]")


def main() -> None:
    parser = argparse.ArgumentParser(description="Exécute le benchmark de 30 questions")
    parser.add_argument("--tag", default="baseline", help="Nom du run (ex: baseline, hybrid)")
    parser.add_argument(
        "--delay",
        type=float,
        default=0.8,
        help="Pause entre questions (secondes) pour ménager les quotas Free Tier",
    )
    args = parser.parse_args()
    run_evaluation(tag=args.tag, delay_seconds=args.delay)


if __name__ == "__main__":
    main()
