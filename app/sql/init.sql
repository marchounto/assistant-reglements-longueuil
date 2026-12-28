-- Initialisation PostgreSQL + pgvector pour l'assistant règlements Longueuil
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS documents (
    id SERIAL PRIMARY KEY,
    titre TEXT NOT NULL,
    url TEXT NOT NULL,
    version TEXT NOT NULL,
    date_telechargement DATE NOT NULL,
    empreinte_sha256 TEXT NOT NULL UNIQUE,
    embedding_model TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS chunks (
    id SERIAL PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    section_article TEXT NOT NULL,
    page INTEGER NOT NULL,
    texte TEXT NOT NULL,
    embedding vector(1024) NOT NULL,
    tsv tsvector GENERATED ALWAYS AS (
        to_tsvector('french', coalesce(section_article, '') || ' ' || texte)
    ) STORED
);

CREATE INDEX IF NOT EXISTS idx_chunks_document_id ON chunks(document_id);
CREATE INDEX IF NOT EXISTS idx_chunks_embedding_hnsw
    ON chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS idx_chunks_tsv_gin ON chunks USING gin (tsv);

CREATE TABLE IF NOT EXISTS query_logs (
    id SERIAL PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    question TEXT NOT NULL,
    passages_trouves JSONB NOT NULL DEFAULT '[]'::jsonb,
    statut TEXT NOT NULL CHECK (statut IN ('answer', 'refusal')),
    reponse TEXT NOT NULL,
    duree_ms INTEGER NOT NULL,
    tokens_in INTEGER NOT NULL DEFAULT 0,
    tokens_out INTEGER NOT NULL DEFAULT 0,
    cout_usd_estime NUMERIC(10, 6) NOT NULL DEFAULT 0,
    provider TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_query_logs_created_at ON query_logs(created_at);
