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
```

| Service | Port | Rôle |
| :--- | :---: | :--- |
| `frontend` | 3000 | Interface de chat, sources cliquables, panneau documents |
| `backend` | 4000 | Authentification JWT, conversations, historique, appel du service IA |
| `ai-service` | 8000 | Indexation des PDF, recherche hybride, génération (Swagger : `/docs`) |
| `db` | 5432 | Données métier + vecteurs des passages |

## Pipeline RAG

```mermaid
flowchart LR
    subgraph Indexation hors ligne
      P[PDF data/raw] --> C[Découpage par page<br/>~800 caractères] --> E[Embeddings<br/>MiniLM multilingue] --> V[(chunks.embedding<br/>index HNSW)]
    end
    subgraph Question en ligne
      Q[Question] --> D[Recherche dense<br/>pgvector top 20]
      Q --> S[Recherche lexicale<br/>BM25+ top 20]
      D --> R[Fusion RRF]
      S --> R
      R --> X[Reranker<br/>optionnel] --> T[Top 5] --> G[LLM : répondre<br/>uniquement avec ces extraits] --> O[Réponse + sources]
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
| POST | `/chat` | `{question, conversationId?}` → réponse + sources, sauvegardées |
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
| POST | `/ask` | `{question, top_k}` → `{answer, found, sources[]}` |
| POST | `/ingest` | Indexe les PDF nouveaux ou modifiés de `data/raw` |
| GET | `/documents` | Liste des documents et nombre de passages |
| POST | `/documents` | Reçoit un PDF, l'enregistre dans `data/raw` et l'indexe immédiatement |
| DELETE | `/documents/{id}` | Supprime le document, ses passages et le fichier |
| GET | `/documents/{id}/file` | Renvoie le PDF |
| GET | `/health` | État du service et de la base |
