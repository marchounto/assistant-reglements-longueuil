# Limites, gouvernance et confidentialité

## 1. Ce que la démo fait / ne fait pas

- **Périmètre couvert** : uniquement les 8 fiches simplifiées résidentielles de juillet 2025, le règlement `CO-2024-1285` sur les permis et certificats et l’avis modificatif `CO-2025-1317` de la Ville de Longueuil.
- **Hors périmètre** : grilles de zonage par zone/arrondissement (Vieux-Longueuil, Saint-Hubert, Greenfield Park), tarifs exacts en dollars (règlement de tarification séparé), délais administratifs courants, dépôt/approbation de permis et **avis juridiques**.
- **Indépendance** : démo technique indépendante, **non affiliée à la Ville de Longueuil**, sans logo municipal.

## 2. Souveraineté des données et traitement hors Canada

Point clé à préparer pour toute présentation devant une firme ou une municipalité au Québec (Loi 25) :

1. **Mode Gemini API Free Tier (développement 0 $)** : les requêtes transitent par l’infrastructure Google et peuvent être traitées hors du Canada ou utilisées par Google selon les conditions du niveau gratuit.
2. **Mode AWS Bedrock (`ca-central-1`)** :
   - **Amazon Titan Text Embeddings V2** tourne directement dans la région `ca-central-1`.
   - Les modèles **Claude récents** sur Bedrock au Canada passent par un **profil d’inférence cross-region** (`ca.*` / `us.*`) : l’inférence peut donc être routée hors du Canada selon la disponibilité.
3. **Pourquoi c’est acceptable ici** :
   - 100 % des documents indexés sont des **documents publics** de la Ville de Longueuil.
   - L’interface rappelle explicitement de **ne saisir aucun renseignement personnel** (nom, adresse, lot, téléphone).
   - Les journaux techniques (`query_logs`) sont purgés automatiquement après **30 jours**.
4. **Pour une mise en production avec de vraies données citoyennes** :
   - Il faudrait soit utiliser un modèle hébergé strictement au Canada (ou auto-hébergé en VPC privé), soit réaliser une **évaluation des facteurs relatifs à la vie privée (EFVP)** préalable conforme à la Loi 25, accompagnée d’un filtrage PII (anonymisation avant appel LLM).

## 3. Qualité d’extraction PDF et mises à jour réglementaires

- **PDF numérisé (`CO-2024-1285`)** : le règlement officiel téléchargé depuis le site municipal est une image numérisée (sans couche texte native). Il est extrait localement par OCR natif macOS (**Apple Vision** en `fr-CA`) avec mise en cache par empreinte SHA-256. De légères coquilles OCR ponctuelles peuvent subsister ; les passages bruts sont toujours affichés sous chaque réponse pour vérification humaine immédiate.
- **Actualisation des règlements** : chaque source citée affiche explicitement la **version** (ex. `Juillet 2025`, `CO-2024-1285`) et la **date de téléchargement**. En cas d’amendement municipal, il suffit de remplacer le PDF dans `data/raw/`, de relancer `ingest.fetch_docs --scan-local` puis `ingest.index`.
