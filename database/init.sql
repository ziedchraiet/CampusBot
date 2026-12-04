-- Schéma CampusBot (PostgreSQL 16 + pgvector). Exécuté au premier démarrage du conteneur.
CREATE EXTENSION IF NOT EXISTS vector;

-- ---------- Partie métier (backend Node.js) ----------
CREATE TABLE users (
    id            SERIAL PRIMARY KEY,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    full_name     TEXT NOT NULL,
    role          TEXT NOT NULL DEFAULT 'student' CHECK (role IN ('student', 'admin')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE conversations (
    id         SERIAL PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title      TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX conversations_user_idx ON conversations(user_id, updated_at DESC);

CREATE TABLE messages (
    id              BIGSERIAL PRIMARY KEY,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role            TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content         TEXT NOT NULL,
    sources         JSONB NOT NULL DEFAULT '[]',
    -- Avis de l'étudiant sur une réponse : 1 = utile, -1 = pas utile
    feedback        SMALLINT CHECK (feedback IN (-1, 1)),
    feedback_at     TIMESTAMPTZ,
    -- Trace de la requête : temps (ms), premier mot, jetons consommés, modèle
    trace           JSONB,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX messages_conversation_idx ON messages(conversation_id, id);

-- ---------- Partie IA (micro-service FastAPI) ----------
CREATE TABLE documents (
    id         SERIAL PRIMARY KEY,
    filename   TEXT NOT NULL UNIQUE,
    title      TEXT NOT NULL,
    pages      INTEGER NOT NULL,
    checksum   TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 384 = dimension du modèle paraphrase-multilingual-MiniLM-L12-v2
CREATE TABLE chunks (
    id          BIGSERIAL PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    page        INTEGER NOT NULL,
    chunk_index INTEGER NOT NULL,
    content     TEXT NOT NULL,
    embedding   VECTOR(384) NOT NULL
);
CREATE INDEX chunks_document_idx ON chunks(document_id);
CREATE INDEX chunks_embedding_hnsw ON chunks USING hnsw (embedding vector_cosine_ops);
