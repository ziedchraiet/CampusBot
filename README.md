# CampusBot

**Assistant IA (RAG) qui répond aux questions administratives des étudiants à partir des documents
officiels de l'école, en citant le document et la page.**

> Projet fédérateur — ISIL3-1-TA, Institut Polytech Intl — Encadrant : Haythem Ghazouani

[![CI](https://github.com/abbassi-ahmed/projet-federateur-campusbot/actions/workflows/ci.yml/badge.svg)](https://github.com/abbassi-ahmed/projet-federateur-campusbot/actions/workflows/ci.yml)

## Le problème

Les informations administratives (règlement des études, absences, rattrapages, inscriptions,
calendriers) sont réparties dans des dizaines de PDF. Pour une question simple, l'étudiant doit
chercher lui-même ou écrire à la scolarité et attendre parfois plusieurs jours.

**Avec CampusBot, l'étudiant obtient une réponse fiable en quelques secondes au lieu de plusieurs
jours, avec la source pour vérifier.**

Pourquoi l'IA ? L'étudiant écrit « repasser un examen si j'étais malade », le règlement parle de
« session de rattrapage » et d'« absence justifiée » : une recherche par mots-clés échoue. CampusBot
combine une recherche **par le sens** (embeddings) et **par mots-clés** (BM25) pour aussi retrouver
les références exactes comme « article 27 ».

## Architecture

```mermaid
flowchart LR
    F[Frontend<br/>React] -- REST --> B[Backend<br/>Node.js / Express]
    B -- HTTP --> A[Service IA<br/>Python / FastAPI]
    A -- prompt + extraits --> L[LLM<br/>API Groq]
    B --> DB[(PostgreSQL 16<br/>+ pgvector)]
    A --> DB
    A --> R[(Redis<br/>cache)]
```

| Couche | Technologie | Rôle |
| :--- | :--- | :--- |
| Frontend | React 18 + Vite | Chat, sources cliquables, historique, panneau documents |
| Backend principal | Node.js 22 / Express | Authentification JWT, conversations, historique |
| Micro-service IA | Python 3.12 / FastAPI / Pydantic v2 | Indexation PDF, recherche hybride, génération |
| Base de données | PostgreSQL 16 + pgvector (HNSW) | Données métier et vecteurs dans une seule base |
| Cache | Redis 7 | Réponses déjà données servies sans appel au LLM (quota préservé) |
| Embeddings | `paraphrase-multilingual-MiniLM-L12-v2` | Vecteurs de 384 dimensions, multilingues |
| LLM | `openai/gpt-oss-120b` via Groq (compatible OpenAI) | Réponse à partir des extraits uniquement |
| DevOps | Docker Compose, Kubernetes, GitHub Actions | Démarrage en une commande, manifests K8s, CI |

Pipeline RAG : PDF → découpage par page (~800 caractères) → embeddings → pgvector.
Question → cache Redis → (traduction en français si question en anglais) → recherche dense
(pgvector) + lexicale (BM25+) → fusion RRF → reranker multilingue
(`mmarco-mMiniLMv2-L12-H384-v1`) → top 5 → LLM avec consigne stricte → réponse + sources.

Détails : [docs/architecture.md](docs/architecture.md) · choix de pgvector :
[docs/choix_base_vectorielle.md](docs/choix_base_vectorielle.md)

## Prérequis

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (Docker Compose v2)
- Pour le développement sans Docker : Python 3.11+, Node.js 20+
- Une clé API gratuite [Groq](https://console.groq.com) (optionnelle : sans clé, CampusBot affiche
  seulement les passages trouvés)

## Démarrage rapide

```bash
git clone https://github.com/abbassi-ahmed/projet-federateur-campusbot.git
cd projet-federateur-campusbot
cp .env.example .env            # puis renseigner LLM_API_KEY, JWT_SECRET, POSTGRES_PASSWORD
# déposer les PDF officiels dans data/raw/
docker compose up --build
```

Ajoutez les documents depuis l'application (compte admin → **Documents**), ou indexez ceux déposés
dans `data/raw/` (le premier lancement télécharge le modèle d'embeddings) :

```bash
docker compose exec ai-service python -m app.cli
```

| URL | Service |
| :--- | :--- |
| http://localhost:3000 | Application CampusBot |
| http://localhost:3000/api/docs | Swagger de l'API backend (OpenAPI 3) |
| http://localhost:8000/docs | Swagger du service IA |
| http://localhost:4000/api/health | Santé du backend |

Un compte créé avec une adresse listée dans `ADMIN_EMAILS` a le rôle **admin** (scolarité). Depuis
le bouton **Documents**, l'admin peut **envoyer des PDF** (glisser-déposer, 20 Mo max), qui sont
indexés immédiatement, les **ouvrir** et les **supprimer**. Les étudiants voient la liste et peuvent
ouvrir les PDF pour vérifier une source.

Fonctionnalités :

- réponse affichée **au fil de l'eau** (streaming SSE), avec les sources citées et cliquables ;
- avis **👍 / 👎** sur chaque réponse ;
- panneau **Statistiques** (admin) : satisfaction, temps avant le premier mot et temps de réponse
  (P50/P95), jetons consommés et coût estimé, dernières réponses jugées pas utiles.

## Développement local

```bash
# Base de données seule
docker compose up db

# Service IA
cd ai-service
python -m venv .venv && source .venv/bin/activate
pip install --extra-index-url https://download.pytorch.org/whl/cpu torch
pip install -r requirements-dev.txt
DATABASE_URL=postgresql://campusbot:<mot_de_passe>@localhost:5432/campusbot uvicorn app.main:app --reload

# Backend
cd backend && npm install
DATABASE_URL=... JWT_SECRET=dev AI_SERVICE_URL=http://localhost:8000 npm run dev

# Frontend (proxy /api vers localhost:4000)
cd frontend && npm install && npm run dev     # http://localhost:5173
```

## Tests et qualité

```bash
cd ai-service && ruff check . && mypy && pytest --cov=app   # LLM, modèles, base et Redis remplacés par des doublures
cd backend && npm test                              # base et service IA en mémoire
cd frontend && npm run build
```

La CI GitHub Actions exécute ces étapes à chaque push et pull request, et valide les manifests
Kubernetes (kustomize + kubeconform). Couverture du service IA : 89 %. La CD publie les images
Docker sur ghcr.io (et déploie `main`), la CT vérifie la qualité du RAG à chaque changement :
voir [docs/ci_cd_ct.md](docs/ci_cd_ct.md).

### PoC de la brique IA (séance 3)

Script autonome, sans base de données ni serveur : les PDF de `data/raw/` sont indexés en mémoire,
puis chaque question passe par le même pipeline que l'API et ressort validée par le schéma Pydantic
`AIAnalysisResult`, avec sa latence. La classe réutilisable est `AIService`
([ai-service/app/ai_service.py](ai-service/app/ai_service.py)).

```bash
cd ai-service
python poc_inference.py               # 3 questions réelles puis 5 cas limites
python poc_inference.py -q "Combien coûte la 3e année ?"
python poc_inference.py --benchmark   # tableau de docs/ai_benchmark.md
```

### Évaluation du RAG

Jeu de test : [`ai-service/evaluation/questions.json`](ai-service/evaluation/questions.json)
(58 questions sur un règlement fictif, dont 15 en anglais et 8 hors corpus). Résultats et méthode :
[docs/evaluation.md](docs/evaluation.md).

```bash
# Indexer le document de test (ou l'envoyer depuis le panneau Documents)
cp ai-service/evaluation/corpus/*.pdf data/raw/ && docker compose exec ai-service python -m app.cli
# Recherche seule (sans quota LLM) : Recall@k et MRR pour 4 configurations
docker compose exec ai-service python -m app.evaluation --out /data/eval
# + réponses générées et LLM juge (faithfulness, relevance)
docker compose exec ai-service python -m app.evaluation --generate --judge --out /data/eval
```

## Structure du dépôt

```
├── ai-service/        Micro-service IA (FastAPI) : ingestion, recherche hybride, génération
├── backend/           API métier (Node.js / Express) : auth, conversations, historique
├── frontend/          Interface web (React + Vite)
├── database/          Schéma SQL (init.sql)
├── data/raw/          Corpus de PDF officiels (non versionné)
├── ai-service/evaluation/  Jeu de test et document fictif pour l'évaluation
├── deploy/            Configuration Caddy (HTTPS) pour la production
├── k8s/               Manifests Kubernetes (Ingress, Deployments, HPA, StatefulSet PostgreSQL)
├── docs/              Fiche de cadrage, backlog, architecture, évaluation, déploiement
├── docker-compose.yml
└── docker-compose.prod.yml   Surcouche de production (voir docs/deploiement.md)
```

## Documentation du projet

- [Fiche de cadrage](docs/fiche_cadrage.md)
- [Backlog MoSCoW](docs/backlog_moscow.md)
- [Architecture et schéma de la base](docs/architecture.md)
- [Choix de la base vectorielle](docs/choix_base_vectorielle.md)
- [Évaluation du RAG](docs/evaluation.md)
- [Benchmark de la brique IA (séance 3)](docs/ai_benchmark.md)
- [Chaîne CI / CD / CT](docs/ci_cd_ct.md)
- [Déploiement en ligne](docs/deploiement.md)
- [Déploiement Kubernetes](docs/kubernetes.md)
- [Présentation (PDF)](docs/CampusBot_Presentation.pdf)

## Méthode de travail

- `main` : versions validées (protégée) · `develop` : intégration · `feature/<nom>` : une fonctionnalité
- Intégration par Pull Request vers `develop`, CI verte obligatoire
- Commits au format [Conventional Commits](https://www.conventionalcommits.org/fr/) (`feat:`, `fix:`, `docs:`…)
- Aucun secret dans Git : `.env` est ignoré, `.env.example` sert de modèle

## Équipe

| Membre | Rôle |
| :--- | :--- |
| Ahmed Abbassi | Data & RAG — corpus, embeddings, recherche hybride, service IA, métriques |
| Zied Chraiet | Backend & API — Node.js / Express, authentification, PostgreSQL |
| Mohamed Amine Sehiri | Frontend & DevOps — React, Docker Compose, CI/CD |

## Feuille de route

- [x] S1 — Cadrage, backlog MoSCoW, dépôt
- [x] S2 — Architecture, schéma de la base, Docker Compose, pipeline d'indexation
- [ ] S2 — Constituer le corpus réel (20 à 50 PDF officiels)
- [x] S3 — Jeu de questions de test, mesure Recall@k, MRR, faithfulness et relevance
- [x] S3 — PoC autonome de la brique IA (`poc_inference.py`), classe `AIService`, benchmark
- [x] S4–S5 — Réponse en streaming (SSE), avis utile / pas utile, traces et statistiques
- [x] S5 — Envoi et gestion des documents depuis l'application
- [x] S6 — Couverture de tests ≥ 80 % (85 %), typage mypy dans la CI
- [x] S6 — Questions en anglais (traduction avant recherche), cache Redis des réponses
- [x] S7 — Manifests Kubernetes (validés dans la CI)
- [ ] S6 — Protection des branches `main` et `develop` sur GitHub
- [ ] S7 — Mise en production sur un hébergeur cloud (configuration prête : docs/deploiement.md)
