# Assistant Règlements — Ville de Longueuil (Démo RAG)

[![CI](https://github.com/marchounto/assistant-reglements-longueuil/actions/workflows/ci.yml/badge.svg)](https://github.com/marchounto/assistant-reglements-longueuil/actions/workflows/ci.yml)

> **Démo indépendante, non affiliée à la Ville de Longueuil.**
> Cet outil est un démonstrateur technique s’appuyant uniquement sur des documents publics municipaux. Il ne dépose aucune demande de permis et ne constitue pas un avis juridique.

Assistant RAG (*Retrieval-Augmented Generation*) en français répondant aux questions citoyennes sur les **permis de rénovation résidentielle à Longueuil** (rénovation, agrandissement, portes/fenêtres, balcon/plate-forme, clôture, piscine, garage isolé, remise). Il cite systématiquement **le document, la section/article et la page**, et **refuse de répondre** dès que les passages ne suffisent pas.

---

## Résultats mesurés (benchmark figé de 30 questions)

Les 30 questions ([eval/questions.json](eval/questions.json) : 10 directes, 8 formulées en langage citoyen, 4 multi-passages, 8 pièges hors corpus) ont été rédigées **avant** le réglage du RAG, puis mesurées à chaque itération :

| Critère | `baseline` (vectoriel pur) | `v2_hybrid` (RRF + seuil 0,645) | **`v3_bylaw_hybrid` (retenue)** | Seuil cible | Statut |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Rappel Top-5 (normales) | 22 / 22 | 22 / 22 | **22 / 22 (100 %)** | — | OK |
| Normales exactes | 19 / 22 auto (20 / 22 revue) | 20 / 22 auto (21 / 22 revue) | **21 / 22 auto · 22 / 22 revue** | ≥ 19 / 22 | Atteint |
| Faux refus | 2 | 1 | **0** | min | Atteint |
| Pièges refusés | 8 / 8 (0 par seuil) | 8 / 8 (6 par seuil, 2 LLM) | **8 / 8 (6 par seuil, 2 LLM)** | ≥ 7 / 8 | Atteint |
| Exactitude des citations | 19 / 20 | 21 / 21 (100 %) | **22 / 22 (100 %)** | 100 % | Atteint |
| Latence médiane | 3,08 s | 1,72 s | **1,44 s** | < 8 s | Atteint |
| Coût total (Gemini Free Tier) | 0,00 $ | 0,00 $ | **0,00 $** | < 5 $ US | Atteint |

Rapports horodatés complets dans [eval/results/](eval/results/). *(Sur `Q15`, la réponse est exacte et cite la page 2 de *Fiche — Garage isolé*, qui reprend mot pour mot la règle de la page 1.)*

---

## Architecture

### Version locale & déploiement gratuit

```mermaid
flowchart TD
    subgraph Indexation["Indexation idempotente (par SHA-256)"]
        PDF["10 PDF publics Longueuil\n(8 fiches + CO-2024-1285 + CO-2025-1317)"] --> EXT["Extraction pdfplumber\n(+ OCR Apple Vision si scanné)"]
        EXT --> CHK["Découpage par section/article\n(titre conservé si section longue)"]
        CHK --> EMB1["EmbeddingProvider (1 024 dim)\nGemini / Bedrock Titan V2"]
        EMB1 --> PG[("PostgreSQL 16 + pgvector\n(Docker local ou Neon gratuit)")]
    end

    subgraph Runtime["À chaque question (POST /ask)"]
        UI["Page HTML (auth, 10 exemples, /stats)"] --> API["FastAPI"]
        API --> EMB2["EmbeddingProvider"]
        EMB2 --> RET["Recherche hybride Top-5\npgvector + tsvector RRF + codes règlements"]
        PG --> RET
        RET --> GATE{"Score Top-1\n≥ 0,645 ?"}
        GATE -- Non --> REF["Refus direct (~250 ms)\nRenvoi vers Longueuil / 311"]
        GATE -- Oui --> LLM["LLMProvider (JSON strict)\nGemini Flash Lite / Bedrock Claude Haiku"]
        LLM --> VERIF{"Citation valide ?"}
        VERIF -- Non --> REF
        VERIF -- Oui --> ANS["Réponse sourcée\n(doc, version, section, page)"]
        ANS --> LOG["query_logs (purge auto 30 j)"]
        REF --> LOG
    end
```

### Version cible production (documentée, non déployée)

En production pour une municipalité, PostgreSQL/`pgvector` migre sur **Amazon RDS** (VPC privé, chiffré KMS) et FastAPI sur un service conteneurisé géré (**AWS App Runner** ou **ECS Fargate**) derrière **AWS WAF**, avec un rôle IAM limité aux 2 modèles Bedrock en `ca-central-1`. Voir [docs/architecture.md](docs/architecture.md) et [docs/limites_et_confidentialite.md](docs/limites_et_confidentialite.md).

---

## Structure du dépôt

| Dossier / Fichier | Contenu |
| :--- | :--- |
| `ingest/` | Recensement (`fetch_docs.py`), extraction `pdfplumber` + fallback OCR macOS (`extract.py`, `ocr_macos.swift`), découpage par section/article (`chunker.py`), indexation idempotente (`index.py`) |
| `app/` | API FastAPI (`main.py` : `/health`, `/stats`, `/ask`, `/`), recherche hybride + épinglage codes règlements (`retrieval.py`), orchestration RAG + double verrou de refus (`rag.py`), sécurité mot de passe + rate limit (`security.py`), couche multi-fournisseurs (`providers/gemini.py`, `providers/bedrock.py`), interface web guidée (`static/index.html`) |
| `eval/` | Jeu figé de 30 questions (`questions.json`), script de mesure (`run_eval.py`) et rapports (`results/`) |
| `infra/` | Terraform AWS : rôle IAM moindre privilège limité aux 2 modèles Bedrock (`iam_bedrock.tf`) + alerte AWS Budgets à 5 $ US (`budget.tf`) |
| `Dockerfile`, `render.yaml` | Déploiement conteneurisé gratuit (0 $/mois sur Render + Neon + Gemini Free Tier) |
| `.github/workflows/ci.yml`, `.gitlab-ci.yml` | Pipelines CI (lint `ruff`, `pytest`, `terraform validate`) |
| `docs/` | Schéma local & cible prod (`architecture.md`), guide déploiement 0 $ (`deploiement_gratuit.md`), limites & Loi 25 (`limites_et_confidentialite.md`), trame vidéo 3 min (`script_demo_3min.md`) |
| `data/raw/manifest.json` | Inventaire versionné des 10 documents publics (titre, URL, version, date, SHA-256 ; les PDFs bruts sont exclus via `.gitignore`) |

---

## Démarrage rapide en local

### Prérequis
- Python 3.12+ et [`uv`](https://docs.astral.sh/uv/)
- Docker Desktop (pour PostgreSQL 16 + `pgvector`)
- Une clé API gratuite [Google AI Studio](https://aistudio.google.com/) (mode par défaut `PROVIDER=gemini`, **0 $**) **ou** des identifiants AWS `ca-central-1` (mode `PROVIDER=bedrock`)

### 1. Configurer `.env` et démarrer PostgreSQL + `pgvector`

```bash
cp .env.example .env
# Renseigner GEMINI_API_KEY, POSTGRES_PASSWORD, DATABASE_URL et APP_PASSWORD dans .env

uv sync --python 3.12
docker compose up -d
uv run python scripts/smoke_test.py
```

### 2. Placer les PDFs municipaux et indexer

Déposez les 8 fiches techniques (juillet 2025) et le règlement `CO-2024-1285` de la Ville de Longueuil dans `data/raw/` (voir [data/raw/manifest.json](data/raw/manifest.json)), puis :

```bash
uv run python -m ingest.fetch_docs --scan-local
uv run python -m ingest.index
```

### 3. Lancer l’interface web et l’API

```bash
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Ouvrez ensuite [http://127.0.0.1:8000](http://127.0.0.1:8000) (mot de passe défini par `APP_PASSWORD` dans `.env`).

### 4. Relancer les tests et l’évaluation

```bash
uv run ruff check .
uv run pytest -q
uv run python -m eval.run_eval --tag verification --delay 2.0
```

---

## Déploiement en ligne gratuit (0 $/mois — Option 2)

Le projet est prêt pour un déploiement portfolio **24/7 à 0 $/mois** avec **Neon** (PostgreSQL + `pgvector` gratuit), **Render** (Web Service Docker Free Tier via [render.yaml](render.yaml)) et **Gemini API Free Tier**. Suivez le guide pas-à-pas dans [docs/deploiement_gratuit.md](docs/deploiement_gratuit.md).

---

## Basculer sur AWS Bedrock (`ca-central-1`)

Le schéma vectoriel (`vector(1024)`) est identique entre **Gemini (`gemini-embedding-001`, 1 024 dim)** et **Amazon Titan Text Embeddings V2 (1 024 dim)**. Pour basculer sur Bedrock :

1. Déployer (optionnel) le rôle IAM minimal et l’alerte budget 5 $ US définis dans [infra/](infra/).
2. Dans `.env`, passer `PROVIDER=bedrock` et renseigner `BEDROCK_LLM_MODEL` selon le profil d’inférence actif dans `ca-central-1`.
3. Ré-indexer avec `uv run python -m ingest.index --force`.

---

## Sécurité et confidentialité

- Aucun secret, mot de passe en dur ni fichier `.env` dans le dépôt ; base locale liée uniquement à `127.0.0.1:5432`.
- Page web protégée par mot de passe (`X-App-Password`) et limitation de débit (`RATE_LIMIT_PER_MINUTE`).
- Purge automatique de la table `query_logs` au-delà de 30 jours (`LOG_RETENTION_DAYS=30`).
- **Note souveraineté / Loi 25** : les documents sont 100 % publics et aucun renseignement personnel n’est collecté. Avant tout usage avec de vraies données citoyennes, un modèle hébergé strictement au Canada ou une EFVP préalable serait requis (détails dans [docs/limites_et_confidentialite.md](docs/limites_et_confidentialite.md)).
