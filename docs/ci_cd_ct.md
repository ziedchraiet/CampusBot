# Chaîne CI / CD / CT

Trois workflows GitHub Actions (`.github/workflows/`) vérifient, livrent et surveillent la qualité
de CampusBot.

```
 push / pull request
        │
        ▼
 ┌──────────────┐  succès sur main/develop  ┌──────────────────────┐   main   ┌────────────┐
 │  CI (ci.yml) │ ────────────────────────▶ │  CD : images Docker  │ ───────▶ │ CD : déploi│
 │ lint, typage │                           │  publiées sur ghcr.io│          │ ement SSH  │
 │ tests, k8s   │                           └──────────────────────┘          └────────────┘
 └──────────────┘
        ▲
        │ modification de ai-service/** · chaque lundi · à la demande
 ┌──────────────────────────────┐
 │ CT (ct.yml) : qualité du RAG │  échoue si une métrique passe sous son seuil
 └──────────────────────────────┘
```

## CI — intégration continue (`ci.yml`)

À chaque push et pull request :

| Job | Vérifications |
| :--- | :--- |
| `ai-service` | Ruff (lint + format), mypy (typage), Pytest : 108 tests, couverture 89 % |
| `backend` | Tests Node (`node --test`) : 28 tests, couverture 95 % |
| `frontend` | Build de production Vite |
| `k8s` | Manifests Kubernetes rendus (kustomize) et validés (kubeconform) |

Une pull request ne peut être fusionnée que si les 4 jobs sont verts.

## CD — livraison et déploiement continus (`cd.yml`)

Déclenché quand la CI réussit sur `main` ou `develop` (ou à la main) :

1. **Images** : les 3 images (`ai-service`, `backend`, `frontend`) sont construites et publiées sur
   GitHub Container Registry :
   `ghcr.io/abbassi-ahmed/campusbot-<service>:<sha>`, `:<branche>` et `:latest` pour `main`.
   Chaque version est donc traçable jusqu'au commit et peut être réinstallée (retour arrière).
2. **Déploiement** (branche `main` seulement) : connexion SSH au serveur,
   `git reset --hard origin/main`, puis `docker compose … up -d --build`, puis vérification que
   `https://<domaine>/api/health` répond (jusqu'à 5 minutes). Sans serveur configuré, cette étape
   est ignorée et les images restent publiées.

Secrets à créer dans GitHub (Settings → Secrets and variables → Actions) pour activer le déploiement :

| Secret | Contenu |
| :--- | :--- |
| `DEPLOY_HOST` | adresse IP ou nom du serveur |
| `DEPLOY_USER` | utilisateur SSH |
| `DEPLOY_SSH_KEY` | clé privée SSH (dédiée au déploiement) |
| `DEPLOY_DOMAIN` | domaine du site, ex. `campusbot.example.com` |

L'environnement GitHub `production` permet d'exiger une validation manuelle avant chaque
déploiement.

## CT — évaluation continue de la qualité du RAG (`ct.yml`)

Un RAG peut se dégrader sans qu'aucun test unitaire n'échoue : un prompt modifié, un autre modèle,
un découpage différent… La CT rejoue le **jeu de questions de référence**
(`ai-service/evaluation/questions.json`) sur le document de test et compare les résultats à des
seuils. Elle utilise le vrai pipeline (embeddings, BM25, reranker, LLM), indexé en mémoire.

| Quand | Ce qui est mesuré |
| :--- | :--- |
| Chaque modification de `ai-service/**` (PR et push) | Recherche seule, sans LLM ni quota : Recall@5 et MRR sur 37 questions |
| Chaque lundi à 6 h et à la demande (`workflow_dispatch`) | + 12 réponses générées : exactitude, refus des questions hors corpus, latence P95 |

| Métrique | Seuil | Mesure actuelle |
| :--- | :---: | :---: |
| Recall@5 (bon passage dans les 5 premiers) | ≥ 95 % | 100 % |
| MRR@10 | ≥ 0,80 | 0,91 |
| Réponses exactes (mots-clés attendus) | ≥ 85 % | 100 % (12/12) |
| Refus des questions hors corpus | 100 % | 100 % |
| Latence P95 | ≤ 5 000 ms | 678 ms |

Le rapport s'affiche dans le résumé du job GitHub et les métriques sont archivées
(`metriques-rag`). Pour les réponses générées, ajoutez le secret `LLM_API_KEY` (clé Groq).

En local :

```bash
cd ai-service
python -m app.quality_gate                # recherche seule
python -m app.quality_gate --generate 12  # + réponses du LLM (clé dans .env)
```
