"""Transactional workspace storage and a revision-keyed, read-only search cache."""

import sqlite3
from contextlib import contextmanager
from threading import Lock
from uuid import uuid4

import numpy as np
from langchain_core.documents import Document

from app.config import get_settings
from app.services.accounts import OWNER, current_identity
from app.services.embedding import get_embeddings
from app.utils.errors import ServiceError

try:
    import faiss
except (ImportError, OSError):
    faiss = None


def _normalize(vectors, count: int) -> np.ndarray:
    try:
        matrix = np.asarray(vectors, dtype="<f4")
        if (
            matrix.ndim != 2
            or matrix.shape[0] != count
            or not 1 <= matrix.shape[1] <= 8192
        ):
            raise ValueError
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        if not np.isfinite(norms).all() or (norms == 0).any():
            raise ValueError
        return np.ascontiguousarray(matrix / norms)
    except (TypeError, ValueError, OverflowError):
        raise ServiceError(
            502, "Invalid embeddings returned. Check the embedding model."
        ) from None


class CosineVectorStore:
    def __init__(self, embeddings, documents, vectors):
        self.embeddings = embeddings
        self.documents = documents
        self.dimension = vectors.shape[1]
        if faiss is not None:
            self.index = faiss.IndexFlatIP(self.dimension)
            self.index.add(vectors)
        else:
            self.index = None
            self.vectors = vectors

    @classmethod
    def from_documents(cls, documents, embeddings):
        vectors = embeddings.embed_documents([doc.page_content for doc in documents])
        return cls(embeddings, documents, _normalize(vectors, len(documents)))

    def similarity_search(self, query: str, k: int = 5) -> list[Document]:
        vector = _normalize([self.embeddings.embed_query(query)], 1)
        if vector.shape[1] != self.dimension:
            raise ServiceError(409, "Embedding dimensions changed. Replace the index.")
        k = min(k, len(self.documents))
        if self.index is not None:
            indices = self.index.search(vector, k)[1][0]
        else:
            indices = np.argsort(-(self.vectors @ vector[0]))[:k]
        return [self.documents[i] for i in indices]


def _workspace_path(probe=False):
    settings = get_settings()
    identity = current_identity.get()
    if probe or settings.access_mode == "shared" or identity is OWNER:
        return settings.vector_store_path / "workspace.sqlite3"
    if not identity or not identity.member_id:
        raise ServiceError(401, "Sign in to access a workspace.")
    return settings.vector_store_path / f"member-{identity.member_id}.sqlite3"


@contextmanager
def _database(probe=False):
    path = _workspace_path(probe)
    db = sqlite3.connect(path, timeout=5)
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS workspace (
            id INTEGER PRIMARY KEY CHECK(id = 1), revision TEXT, model TEXT, dimension INTEGER
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS chunks (
            document TEXT, source TEXT, file_type TEXT, body TEXT, vector BLOB
        )""")
        with db:
            yield db
    finally:
        db.close()


def _state(db):
    row = db.execute("SELECT revision, model, dimension FROM workspace").fetchone()
    return row or (None, None, None)


def workspace_summary(*, probe=False) -> dict:
    with _database(probe) as db:
        db.execute("BEGIN")
        return _summary(db)


def _summary(db) -> dict:
    settings = get_settings()
    revision, model, _ = _state(db)
    documents, chunks = db.execute(
        "SELECT count(DISTINCT document), count(*) FROM chunks"
    ).fetchone()
    identity = current_identity.get()
    access = {}
    if settings.access_mode != "shared" and identity:
        access = {"username": identity.username, "owner": identity is OWNER}
        if identity.personal:
            access.update(
                personal=True,
                workspace_name=identity.workspace_name,
                can_manage=bool(identity.session_digest),
            )
    return {
        **access,
        "documents": documents,
        "chunks": chunks,
        "revision": revision,
        "engine": "FAISS" if faiss is not None else "NumPy",
        "compatible": model is None or model == settings.gemini_embedding_model,
        "chat_model": settings.gemini_chat_model,
        "max_upload_size_mb": settings.max_upload_size_mb,
        "configured": identity.has_key
        if identity and identity.personal
        else bool(settings.google_genai_api_key),
    }


_cache_lock = Lock()
_cache = None


def _invalidate():
    global _cache
    with _cache_lock:
        _cache = None


def _check_revision(expected, actual):
    if expected is not None and expected != (actual or "empty"):
        raise ServiceError(409, "Workspace changed. Refresh the workspace and retry.")


def clear_vector_store(expected=None) -> bool:
    with _database() as db:
        db.execute("BEGIN IMMEDIATE")
        _check_revision(expected, _state(db)[0])
        removed = db.execute("DELETE FROM chunks").rowcount
        db.execute("DELETE FROM workspace")
    _invalidate()
    return bool(removed)


def create_or_update_vector_store(chunks, reset: bool = False, expected=None):
    settings = get_settings()
    summary = workspace_summary()
    _check_revision(expected, summary["revision"])
    if not reset and not summary["compatible"]:
        raise ServiceError(409, "Embedding model changed. Replace the index.")
    if len(chunks) + (0 if reset else summary["chunks"]) > settings.max_index_chunks:
        raise ServiceError(
            413, "Index capacity exceeded. Replace the index or upload fewer files."
        )

    # Finish remote work before acquiring a write transaction or changing existing data.
    vectors = _normalize(
        get_embeddings().embed_documents([d.page_content for d in chunks]), len(chunks)
    )
    dimension = vectors.shape[1]
    upload_id = uuid4().hex
    with _database() as db:
        db.execute("BEGIN IMMEDIATE")
        revision, _, old_dimension = _state(db)
        if revision != summary["revision"]:
            raise ServiceError(
                409, "Workspace changed during upload. Refresh and retry."
            )
        if reset:
            db.execute("DELETE FROM chunks")
        elif old_dimension and old_dimension != dimension:
            raise ServiceError(409, "Embedding dimensions changed. Replace the index.")
        db.executemany(
            "INSERT INTO chunks VALUES (?, ?, ?, ?, ?)",
            (
                (
                    upload_id + d.metadata["source"],
                    d.metadata["source"],
                    d.metadata["file_type"],
                    d.page_content,
                    vector.tobytes(),
                )
                for d, vector in zip(chunks, vectors, strict=True)
            ),
        )
        db.execute(
            "INSERT OR REPLACE INTO workspace VALUES (1, ?, ?, ?)",
            (upload_id, settings.gemini_embedding_model, dimension),
        )
        # Return the revision we just wrote, even if another upload commits immediately after us.
        updated = _summary(db)
    _invalidate()
    return updated


def load_vector_store(expected=None):
    global _cache
    with _cache_lock, _database() as db:
        db.execute("BEGIN")
        revision, model, dimension = _state(db)
        _check_revision(expected, revision)
        if not revision:
            raise ServiceError(
                400, "No indexed documents found. Upload files before querying."
            )
        if model != get_settings().gemini_embedding_model:
            raise ServiceError(409, "Embedding model changed. Replace the index.")
        cache_key = (_workspace_path(), revision)
        if _cache is not None and _cache[0] == cache_key:
            return _cache[1]
        documents, vectors = [], []
        for source, file_type, body, vector in db.execute(
            "SELECT source, file_type, body, vector FROM chunks"
        ):
            if len(vector) != dimension * 4:
                raise ServiceError(
                    503, "The stored index is damaged. Restore or replace it."
                )
            documents.append(
                Document(
                    page_content=body,
                    metadata={"source": source, "file_type": file_type},
                )
            )
            vectors.append(np.frombuffer(vector, dtype="<f4"))
        store = CosineVectorStore(
            get_embeddings(), documents, _normalize(vectors, len(documents))
        )
        _cache = cache_key, store
        return store


def get_relevant_documents(question: str, k: int | None = None, expected=None):
    return load_vector_store(expected).similarity_search(
        question, k=k or get_settings().retrieval_k
    )
