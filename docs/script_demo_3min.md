# Trame de la vidéo de démonstration (3 minutes)

## 0:00 – 0:30 · Le problème & la promesse
- Montrer l’interface web ouverte en local (ou via tunnel sécurisé) avec le bandeau « Démo indépendante, non affiliée à la Ville de Longueuil ».
- Expliquer en une phrase : *« Un citoyen veut savoir s’il lui faut un permis, quels documents fournir et quelles normes respecter ; l’assistant répond uniquement à partir des 10 documents publics de Longueuil, cite document + section/article + page, et refuse dès que l’information manque. »*

## 0:30 – 1:15 · Démonstration en direct (3 questions)
1. **Question citoyenne** (ex. *« Quelle grandeur maximale peut avoir mon cabanon dans la cour d'une maison unifamiliale ? »*) :
   - Montrer la réponse exacte (`20 m²`, max 10 % du terrain), la citation précise (*Fiche — Bâtiment accessoire isolé, p. 1*), le bloc dépliable **Passages trouvés**, la latence (< 8 s) et le coût.
2. **Question multi-passages** (ex. *« Quels documents dois-je fournir pour construire un garage isolé, et à quelle distance minimale doit-il être de ma maison et d'une remise ? »*) :
   - Montrer que l’assistant combine la page 1 (normes de distance) et les pages 4–5 (documents obligatoires) avec leurs citations respectives.
3. **Question piège** (ex. *« Combien coûte exactement en dollars le permis de construction pour un garage isolé en 2026 ? »*) :
   - Montrer le **refus propre** (badge ambre) et le renvoi vers `longueuil.quebec` / 311 — zéro chiffre inventé.

## 1:15 – 2:15 · Fiabilité mesurée & architecture
- Montrer le rapport d’évaluation dans `eval/results/` : 30 questions écrites avant tuning (10 directes, 8 citoyennes, 4 multi-passages, 8 pièges) et les 4 seuils atteints.
- Montrer brièvement le schéma dans `docs/architecture.md` : PostgreSQL + `pgvector`, découpage par section/article, double verrou de refus (seuil cosinus + consigne stricte + validation des citations), et couche `providers/` permettant de tourner à **0 $** sur Gemini Free Tier et de basculer sur **AWS Bedrock (`ca-central-1`)** par simple variable d’environnement.

## 2:15 – 3:00 · Sécurité, gouvernance & passage en production
- Mentionner les garde-fous déjà implémentés : mot de passe, rate limit, purge automatique des journaux à 30 jours, Terraform IAM moindre privilège + alerte budget 5 $ US (`infra/`), CI GitHub Actions + GitLab CI.
- Adresser proactivement la question **Loi 25 / souveraineté** : documents 100 % publics ici, zéro donnée personnelle, et nécessité d’un modèle hébergé au Canada ou d’une EFVP avant toute donnée citoyenne réelle.
