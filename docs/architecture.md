# Architecture de CampusBot

## Vue d'ensemble

```mermaid
flowchart LR
    U[Étudiant / Scolarité] --> F[Frontend<br/>React + Vite]
    F -- REST /api --> B[Backend principal<br/>Node.js / Express]
    B -- HTTP /ask /ingest --> A[Micro-service IA<br/>Python / FastAPI]
    A -- prompt + extraits --> L[LLM<br/>API Groq]
    B --> DB[(PostgreSQL 16<br/>+ pgvector)]
    A --> DB
    A --> R[(Redis<br/>cache des réponses)]
```

| Service | Port | Rôle |
| :--- | :---: | :--- |
| `frontend` | 3000 | Interface de chat, sources cliquables, panneau documents |
| `backend` | 4000 | Authentification JWT, conversations, historique, appel du service IA |
| `ai-service` | 8000 | Indexation des PDF, recherche hybride, génération (Swagger : `/docs`) |
| `db` | 5432 | Données métier + vecteurs des passages |
| `redis` | — | Cache des réponses déjà données (non exposé, sans persistance) |

## Pipeline RAG

```mermaid
flowchart LR
    subgraph Indexation hors ligne
      P[PDF data/raw] --> C[Découpage par page<br/>~800 caractères] --> E[Embeddings<br/>MiniLM multilingue] --> V[(chunks.embedding<br/>index HNSW)]
    end
    subgraph Question en ligne
      Q[Question] --> K{Déjà en cache ?}
      K -- oui --> O
      K -- non --> TR[Traduction en français<br/>si question en anglais]
      TR --> D[Recherche dense<br/>pgvector top 10]
      TR --> S[Recherche lexicale<br/>BM25+ top 10]
      D --> R[Fusion RRF]
      S --> R
      R --> X[Reranker<br/>mmarco multilingue] --> T[Top 5] --> G[LLM : répondre<br/>uniquement avec ces extraits] --> O[Réponse + sources]
    end
```

## Schéma de la base de données

```mermaid
erDiagram
    users ||--o{ conversations : possède
    conversations ||--o{ messages : contient
    documents ||--o{ chunks : "découpé en"
    users {
        int id PK
        text email UK
        text password_hash
        text full_name
        text role "student | admin"
    }
    conversations {
        int id PK
        int user_id FK
        text title
        timestamptz updated_at
    }
    messages {
        bigint id PK
        int conversation_id FK
        text role "user | assistant"
        text content
        jsonb sources
        smallint feedback "1 | -1"
        jsonb trace "temps, jetons"
    }
    documents {
        int id PK
        text filename UK
        text title
        int pages
        text checksum
    }
    chunks {
        bigint id PK
        int document_id FK
        int page
        int chunk_index
        text content
        vector embedding "384 dimensions"
    }
```

Le script complet est dans [`database/init.sql`](../database/init.sql).

## API

### Backend (`/api`, JWT requis sauf auth et health)

| Méthode | Route | Description |
| :--- | :--- | :--- |
| POST | `/auth/register` | Créer un compte étudiant (admin si l'e-mail est dans `ADMIN_EMAILS`) |
| POST | `/auth/login` | Connexion, renvoie un jeton JWT |
| GET | `/auth/me` | Utilisateur connecté |
| POST | `/chat/stream` | `{question, conversationId?}` → flux SSE : `meta`, `sources`, `token`…, `done` (message sauvegardé avec sa trace) ou `error` |
| POST | `/chat` | Même chose sans streaming (réponse complète en JSON) |
| PUT | `/messages/:id/feedback` | `{value: 1 \| -1 \| 0}` : avis 👍/👎 sur une de ses réponses |
| GET | `/admin/stats` | Indicateurs des 30 derniers jours : satisfaction, latences P50/P95, jetons, coût — admin |
| GET | `/conversations` | Historique de l'utilisateur |
| GET | `/conversations/:id/messages` | Messages d'une conversation |
| GET | `/documents` | Documents indexés |
| GET | `/documents/:id/file` | Ouvrir le PDF d'origine |
| POST | `/admin/documents` | Envoyer un PDF (multipart, champ `file`, 20 Mo max) — admin |
| DELETE | `/admin/documents/:id` | Supprimer un document et ses passages — admin |
| POST | `/admin/reindex` | Réindexer tout le dossier `data/raw` — admin |

### Micro-service IA (documentation interactive : http://localhost:8000/docs)

| Méthode | Route | Description |
| :--- | :--- | :--- |
| POST | `/ask/stream` | `{question, top_k}` → flux SSE : `sources`, `token`…, `done` (`{answer, found, sources, trace}`) ou `error` |
| POST | `/ask` | `{question, top_k}` → `{answer, found, sources[], trace}` |
| POST | `/ingest` | Indexe les PDF nouveaux ou modifiés de `data/raw` |
| GET | `/documents` | Liste des documents et nombre de passages |
| POST | `/documents` | Reçoit un PDF, l'enregistre dans `data/raw` et l'indexe immédiatement |
| DELETE | `/documents/{id}` | Supprime le document, ses passages et le fichier |
| GET | `/documents/{id}/file` | Renvoie le PDF |
| GET | `/health` | État du service et de la base |

## Streaming, traces et avis

1. Le service IA cherche les passages, envoie l'événement `sources`, puis relaie la réponse du LLM
   morceau par morceau (`token`). Les citations coupées entre deux morceaux (`【1` puis `】`) sont
   retenues puis normalisées en `[1]`.
2. Le backend relaie le flux au navigateur (`X-Accel-Buffering: no` pour que nginx ne le mette pas
   en mémoire tampon). Si l'étudiant ferme l'onglet, la requête au LLM est annulée.
3. À la fin (`done`), le backend enregistre la réponse avec sa **trace** (`messages.trace`) :
   temps de recherche, temps avant le premier mot (TTFT), durée de génération, durée totale,
   jetons d'entrée et de sortie, modèle utilisé.
4. L'étudiant peut noter chaque réponse 👍/👎 (`messages.feedback`).
5. Le panneau **Statistiques** (admin) agrège ces traces sur 30 jours : satisfaction, P50/P95 du
   premier mot et de la réponse complète, jetons et coût estimé (`LLM_PRICE_INPUT_PER_M`,
   `LLM_PRICE_OUTPUT_PER_M`, en dollars par million de jetons ; 0 avec l'offre gratuite de Groq).

Les traces sont stockées dans PostgreSQL plutôt que dans un outil externe (Langfuse) : aucun
service ni compte supplémentaire, et les données restent dans l'école.

## Questions en anglais et cache

- **Anglais (US-09)** : le corpus est en français. Une question détectée comme anglaise est traduite
  en français par un petit modèle (`openai/gpt-oss-20b`) avant la recherche, sinon BM25 ne relie
  pas « refund » à « remboursement ». Le LLM reçoit la traduction comme question (posée en
  anglais, elle le rendait trop prudent) et l'original pour répondre en anglais. Mesures : [evaluation.md](evaluation.md#3-questions-en-anglais-us-09).
- **Cache Redis** : la réponse à une question déjà posée est servie sans recherche ni appel au LLM.
  Clé = version du corpus + modèle + consignes + question normalisée ; tout envoi ou suppression de
  document change la version du corpus. Seules les réponses avec sources sont gardées (jamais les
  refus). Durée de vie 24 h, 64 Mo maximum. Redis en panne : le service répond sans cache.

Quota du LLM : sur une erreur 429 (quota gratuit de Groq dépassé) ou 5xx, le service IA attend
(`Retry-After`, 20 s max) et réessaie jusqu'à 3 fois ; ensuite il renvoie un message clair.
