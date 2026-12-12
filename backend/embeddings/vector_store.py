"""Persist document chunks in Chroma and rank them by cosine similarity."""

from functools import cached_property
from pathlib import Path
from threading import Lock

import chromadb
from chromadb.utils import embedding_functions
from langchain_core.documents import Document

EMBEDDING_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
_BATCH_SIZE = 500


class VectorStore:
    def __init__(self, data_dir: Path, embedding_function=None):
        self._path = data_dir
        self._embedding_function = embedding_function
        self._embedding_lock = Lock()
        self._collection_lock = Lock()

    @cached_property
    def _collection(self):
        client = chromadb.PersistentClient(path=str(self._path))
        return client.get_or_create_collection(
            name="knowledge_documents",
            embedding_function=None,
            metadata={"hnsw:space": "cosine"},
        )

    def _embed(self, texts: list[str]):
        with self._embedding_lock:
            if self._embedding_function is None:
                self._embedding_function = embedding_functions.SentenceTransformerEmbeddingFunction(
                    model_name=EMBEDDING_MODEL_NAME,
                    device="cpu",
                )
            return self._embedding_function(texts)

    def store_chunks(self, chunks: list[Document]) -> None:
        if not chunks:
            return
        document_id = chunks[0].metadata["document_id"]
        with self._collection_lock:
            # A previous indexing attempt may have committed only some batches.
            self._collection.delete(where={"document_id": document_id})

        for start in range(0, len(chunks), _BATCH_SIZE):
            batch = chunks[start : start + _BATCH_SIZE]
            texts = [chunk.page_content for chunk in batch]
            embedding_inputs = [
                f"{chunk.metadata['heading']}\n{text}" if chunk.metadata["heading"] else text
                for chunk, text in zip(batch, texts, strict=True)
            ]
            vectors = self._embed(embedding_inputs)
            with self._collection_lock:
                self._collection.upsert(
                    ids=[chunk.metadata["chunk_id"] for chunk in batch],
                    documents=texts,
                    metadatas=[chunk.metadata for chunk in batch],
                    embeddings=vectors,
                )

    def search(self, query: str, document_ids: list[str], top_k: int = 5) -> list[dict]:
        vectors = self._embed([query])
        with self._collection_lock:
            results = self._collection.query(
                query_embeddings=vectors,
                n_results=top_k,
                where={"document_id": {"$in": document_ids}},
                include=["documents", "metadatas", "distances"],
            )
        return [
            {**_source(chunk_id, excerpt, metadata), "score": 1.0 - distance}
            for chunk_id, excerpt, metadata, distance in zip(
                results["ids"][0],
                results["documents"][0],
                results["metadatas"][0],
                results["distances"][0],
                strict=True,
            )
        ]

    def passages(self, document_id: str, offset: int, limit: int) -> list[dict]:
        # Chunk IDs retain extraction order for both existing and new uploads.
        ids = [f"{document_id}::{index}" for index in range(offset + 1, offset + limit + 1)]
        with self._collection_lock:
            results = self._collection.get(ids=ids, include=["documents", "metadatas"])
        passages = {
            chunk_id: _source(chunk_id, excerpt, metadata)
            for chunk_id, excerpt, metadata in zip(
                results["ids"], results["documents"], results["metadatas"], strict=True,
            )
        }
        return [passages[chunk_id] for chunk_id in ids if chunk_id in passages]


def _source(chunk_id: str, excerpt: str, metadata: dict) -> dict:
    return {
        "document_id": metadata["document_id"],
        "document_name": metadata["document_name"],
        "location": metadata["location"],
        "excerpt": excerpt,
        "chunk_id": chunk_id,
    }
