"""Accès à PostgreSQL + pgvector."""

from collections.abc import Sequence

import numpy as np
from psycopg_pool import ConnectionPool

from app.ingestion import Chunk
from app.retrieval import Candidate
from app.schemas import DocumentOut


class Repository:
    def __init__(self, pool: ConnectionPool) -> None:
        self.pool = pool

    def ping(self) -> bool:
        with self.pool.connection() as conn:
            conn.execute("SELECT 1")
        return True

    def get_checksum(self, filename: str) -> str | None:
        with self.pool.connection() as conn:
            row = conn.execute(
                "SELECT checksum FROM documents WHERE filename = %s", (filename,)
            ).fetchone()
        return row[0] if row else None

    def replace_document(
        self,
        filename: str,
        title: str,
        pages: int,
        checksum: str,
        chunks: Sequence[Chunk],
        embeddings: np.ndarray,
    ) -> int:
        """Insère ou remplace un document et tous ses passages, dans une seule transaction."""
        with self.pool.connection() as conn, conn.transaction():
            row = conn.execute(
                """
                INSERT INTO documents (filename, title, pages, checksum)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (filename) DO UPDATE
                  SET title = EXCLUDED.title, pages = EXCLUDED.pages,
                      checksum = EXCLUDED.checksum, updated_at = now()
                RETURNING id
                """,
                (filename, title, pages, checksum),
            ).fetchone()
            assert row is not None  # RETURNING renvoie toujours une ligne
            doc_id = row[0]
            conn.execute("DELETE FROM chunks WHERE document_id = %s", (doc_id,))
            with conn.cursor() as cur:
                cur.executemany(
                    """
                    INSERT INTO chunks (document_id, page, chunk_index, content, embedding)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    [
                        (doc_id, c.page, c.index, c.content, emb)
                        for c, emb in zip(chunks, embeddings, strict=True)
                    ],
                )
        return doc_id

    def dense_search(self, embedding: np.ndarray, limit: int) -> list[Candidate]:
        with self.pool.connection() as conn:
            rows = conn.execute(
                """
                SELECT c.id, d.title, d.filename, c.page, c.content,
                       1 - (c.embedding <=> %(v)s) AS score
                FROM chunks c JOIN documents d ON d.id = c.document_id
                ORDER BY c.embedding <=> %(v)s
                LIMIT %(limit)s
                """,
                {"v": embedding, "limit": limit},
            ).fetchall()
        return [Candidate(*row) for row in rows]

    def lexical_corpus(self) -> list[tuple[int, str]]:
        with self.pool.connection() as conn:
            return conn.execute("SELECT id, content FROM chunks ORDER BY id").fetchall()

    def get_chunks(self, ids: Sequence[int]) -> dict[int, Candidate]:
        if not ids:
            return {}
        with self.pool.connection() as conn:
            rows = conn.execute(
                """
                SELECT c.id, d.title, d.filename, c.page, c.content, 0.0
                FROM chunks c JOIN documents d ON d.id = c.document_id
                WHERE c.id = ANY(%s)
                """,
                (list(ids),),
            ).fetchall()
        return {row[0]: Candidate(*row) for row in rows}

    def list_documents(self) -> list[DocumentOut]:
        with self.pool.connection() as conn:
            rows = conn.execute(
                """
                SELECT d.id, d.title, d.filename, d.pages, count(c.id), d.updated_at
                FROM documents d LEFT JOIN chunks c ON c.document_id = d.id
                GROUP BY d.id ORDER BY d.updated_at DESC
                """
            ).fetchall()
        return [
            DocumentOut(
                id=r[0], title=r[1], filename=r[2], pages=r[3], chunks=r[4], updated_at=r[5]
            )
            for r in rows
        ]

    def get_filename(self, document_id: int) -> str | None:
        with self.pool.connection() as conn:
            row = conn.execute(
                "SELECT filename FROM documents WHERE id = %s", (document_id,)
            ).fetchone()
        return row[0] if row else None

    def delete_document(self, document_id: int) -> str | None:
        """Supprime un document et ses passages (ON DELETE CASCADE). Renvoie son nom de fichier."""
        with self.pool.connection() as conn:
            row = conn.execute(
                "DELETE FROM documents WHERE id = %s RETURNING filename", (document_id,)
            ).fetchone()
        return row[0] if row else None
