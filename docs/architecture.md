# Architecture — Version locale et version cible production

## 1. Architecture de la démo locale (actuelle)

Tout fonctionne sur un poste de développement grâce à Docker Compose et FastAPI, sans aucun serveur cloud à payer en continu :

```mermaid
flowchart TD
    subgraph Indexation["Indexation (à la demande)"]
        PDF["PDF publics Longueuil\n(8 fiches + CO-2024-1285 + CO-2025-1317)"] --> EXT["Extraction pdfplumber\n(+ OCR Apple Vision si scanné)"]
        EXT --> CHK["Découpage par section/article\n(titre répété si section longue)"]
        CHK --> EMB1["EmbeddingProvider (1 024 dim)\nGemini Free Tier / Bedrock Titan V2"]
        EMB1 --> PG[("PostgreSQL 16 + pgvector\n(Docker, 127.0.0.1:5432)")]
    end

    subgraph Runtime["À chaque question (POST /ask)"]
        UI["Page HTML (auth + rate limit)"] --> API["FastAPI"]
        API --> EMB2["EmbeddingProvider"]
        EMB2 --> RET["Recherche Top-5\npgvector (+ hybride tsvector RRF)"]
        PG --> RET
        RET --> GATE{"Score Top-1\n≥ seuil ?"}
        GATE -- Non --> REF["Refus direct\n(renvoi vers Longueuil / 311)"]
        GATE -- Oui --> LLM["LLMProvider\n(Gemini Flash Lite / Bedrock Claude Haiku)\nPrompt strict sourcé JSON"]
        LLM --> VERIF{"Citation valide ?"}
        VERIF -- Non --> REF
        VERIF -- Oui --> ANS["Réponse sourcée\n(doc, version, article, page)"]
        ANS --> LOG["query_logs (purge auto 30 j)"]
        REF --> LOG
    end
```

### Exposition temporaire en appel (tunnel)

Pour permettre à un interlocuteur de tester la démo depuis son navigateur ou téléphone pendant un appel, la base reste **strictement inaccessible depuis Internet** (`127.0.0.1:5432`) et seule l’API FastAPI protégée par mot de passe et rate limit est exposée temporairement via un tunnel :

```bash
# Terminal 1 : lancer l'API en local
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 : ouvrir un tunnel temporaire Cloudflare (gratuit, sans compte)
cloudflared tunnel --url http://127.0.0.1:8000
```

Couper le tunnel (`Ctrl+C`) dès la fin de la rencontre.

---

## 2. Architecture cible en production (documentée, non déployée)

En production pour une municipalité ou un organisme public, la base et l’API migreraient sur des services gérés dans la région Canada (`ca-central-1`), avec séparation réseau privé / public :

```mermaid
flowchart LR
    CIT["Citoyen / Navigateur"] --> WAF["AWS WAF + CloudFront\n(rate limit, TLS)"]
    WAF --> APP["Service géré conteneurisé\n(AWS App Runner ou ECS Fargate)\nFastAPI + UI"]
    APP --> RDS[("Amazon RDS PostgreSQL\n+ pgvector (VPC privé, chiffré KMS)")]
    APP --> BR["Amazon Bedrock (ca-central-1)\nRôle IAM minimal (2 modèles)"]
    S3[("Amazon S3\nPDF officiels versionnés")] --> JOB["Job d'ingestion planifié\n(ECS Task / Lambda)"]
    JOB --> RDS
    APP --> CW["CloudWatch Logs & Alarms\n(rétention 30 j, alerte budget)"]
```

### Évolutions clés entre la démo et la production
- **Base de données** : Amazon RDS for PostgreSQL (`pgvector`) en sous-réseau privé, sauvegardes automatiques et chiffrement KMS.
- **Ingestion** : déclenchée automatiquement lors du dépôt d’un nouveau PDF sur S3 (détection par empreinte SHA-256, historisation des versions).
- **Observabilité & coûts** : CloudWatch Metrics/Alarms, tableau de bord de latence p95, suivi des taux de refus et ré-exécution automatique du benchmark de 30 questions à chaque mise à jour de prompt ou de règlement.
- **Identité & confidentialité** : voir [limites_et_confidentialite.md](./limites_et_confidentialite.md).
