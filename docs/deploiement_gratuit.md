# Déploiement en ligne à 0 $/mois (Option 2 — Neon + Render + Gemini Free Tier)

Ce guide permet de mettre l’assistant en ligne **24/7 pour 0 $/mois** (sans carte bancaire requise sur Neon, Render Free et Google AI Studio) pour le partager dans un CV, un portfolio ou lors d’un entretien.

## Architecture gratuite (0 $)

| Composant | Service gratuit | Limites du Free Tier |
| :--- | :--- | :--- |
| **PostgreSQL + `pgvector`** | [Neon](https://neon.tech/) *(ou [Supabase](https://supabase.com/))* | 0,5 Go de stockage, `pgvector` inclus nativement (notre corpus occupe < 5 Mo) |
| **API FastAPI + Page web** | [Render](https://render.com/) (`plan: free` via [render.yaml](../render.yaml)) | 750 h/mois, HTTPS automatique ; mise en veille après 15 min d’inactivité (premier réveil ~30 s) |
| **Embeddings & LLM** | [Google AI Studio](https://aistudio.google.com/) (`PROVIDER=gemini`) | Free Tier 0 $, quotas largement suffisants pour une démo |

---

## Étape 1 — Créer la base PostgreSQL + `pgvector` gratuite (Neon, ~2 min)

1. Crée un compte gratuit sur [neon.tech](https://neon.tech/) et un projet (ex. `assistant-reglements`, région Amérique du Nord Est).
2. Copie la chaîne de connexion **Connection string** (avec `sslmode=require`), ex. :
   `postgresql://<user>:<password>@<host>.neon.tech/neondb?sslmode=require`
3. Depuis ton Mac (dans le dossier du projet), initialise le schéma et pousse les **314 chunks** une seule fois vers Neon :
   ```bash
   DATABASE_URL="postgresql://<user>:<password>@<host>.neon.tech/neondb?sslmode=require" \
     uv run python -m ingest.index
   ```
   > Les PDFs municipaux restent uniquement sur ton Mac : seule la base vectorisée (texte + embeddings 1 024 dim + métadonnées) est stockée sur Neon.

---

## Étape 2 — Déployer l’API + Page web gratuitement (Render, ~3 min)

1. Crée un compte gratuit sur [render.com](https://render.com/) et connecte ton compte GitHub.
2. Clique **New + → Blueprint** (ou **Web Service**) et sélectionne le dépôt `marchounto/assistant-reglements-longueuil`.
3. Render détecte automatiquement [render.yaml](../render.yaml) et [Dockerfile](../Dockerfile).
4. Renseigne uniquement les **3 variables secrètes** (`sync: false`) dans l’interface Render :
   - `GEMINI_API_KEY` : ta clé gratuite Google AI Studio
   - `DATABASE_URL` : l’URL Neon copiée à l’étape 1
   - `APP_PASSWORD` : le mot de passe de démo que tu choisiras (ex. un mot de passe simple à communiquer aux recruteurs/firmes)
5. Lance le déploiement : après ~2–3 min de build Docker, Render te fournit une URL HTTPS permanente `https://assistant-reglements-longueuil.onrender.com`.

---

## Étape 3 — Vérifier le déploiement

1. Ouvre `https://<ton-app>.onrender.com/health` → doit retourner :
   `{"status":"ok","provider":"gemini","database":{"pgvector":true,"documents":10,"chunks":314}}`
2. Ouvre `https://<ton-app>.onrender.com/` → vérifie le bandeau des métriques en direct et teste 1 question normale + 1 question piège avec ton `APP_PASSWORD`.

> [!NOTE]
> **Garde-fou coûts à 0 $** :
> - Sur Render Free, il n’y a aucune facturation automatique en cas de dépassement.
> - Sur Neon Free, le projet se met en pause automatiquement à la limite gratuite sans facturation.
> - Sur Gemini Free Tier (clé sans compte de facturation lié), les appels sont bloqués en 429 si le quota gratuit est atteint — **0 $ garanti**.
