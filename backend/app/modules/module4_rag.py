"""
Module 4: RAG-Based Threat Intelligence Retrieval (Local SentenceTransformers + FAISS).
Runs outside the stream loop; failures never undo saved alerts.
"""
import json
import logging
import os
import threading
from typing import Any, Callable, Dict, List, Optional

import numpy as np

from ..config import KB_PATH, RAG_EMBEDDING_MODEL, RAG_MIN_SCORE, RAG_TOP_K
from ..schemas import RetrievedChunk, RetrievedContext, SuspiciousEvent

logger = logging.getLogger(__name__)

_INDEX_LOCK = threading.Lock()
_CACHED_INDEX: Optional["ThreatIntelIndex"] = None


def get_threat_intelligence_context(threat_type: str) -> str:
    """
    Legacy helper preserved for backward compatibility.
    """
    return f"[Module 4 Placeholder] No threat intelligence data found for '{threat_type}'."


class ThreatIntelIndex:
    """Loads the JSON knowledge base and builds an in-memory FAISS cosine index."""

    def __init__(
        self,
        kb_path: str = KB_PATH,
        model_name: str = RAG_EMBEDDING_MODEL,
        embed_fn: Optional[Callable[[List[str]], np.ndarray]] = None,
    ):
        self.kb_path = kb_path
        self.model_name = model_name
        self._embed_fn = embed_fn
        self._model = None
        self.kb_version: str = "0.0.0"
        self.chunks: List[Dict[str, Any]] = []
        self.embeddings: Optional[np.ndarray] = None
        self._faiss_index = None
        self._load_and_build()

    def _encode(self, texts: List[str]) -> np.ndarray:
        if self._embed_fn is not None:
            vecs = np.asarray(self._embed_fn(texts), dtype="float32")
        else:
            if self._model is None:
                from sentence_transformers import SentenceTransformer

                self._model = SentenceTransformer(self.model_name)
            vecs = np.asarray(self._model.encode(texts, normalize_embeddings=True), dtype="float32")

        norms = np.linalg.norm(vecs, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return vecs / norms

    def _load_and_build(self) -> None:
        if not os.path.exists(self.kb_path):
            raise FileNotFoundError(f"Knowledge base file not found at '{self.kb_path}'.")

        with open(self.kb_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        self.kb_version = str(data.get("kb_version", "1.0.0"))
        self.chunks = list(data.get("chunks", []))
        if not self.chunks:
            self.embeddings = np.zeros((0, 1), dtype="float32")
            return

        texts = [f"{c.get('title', '')}. {c.get('text', '')}" for c in self.chunks]
        self.embeddings = self._encode(texts)

        try:
            import faiss

            dim = self.embeddings.shape[1]
            idx = faiss.IndexFlatIP(dim)
            idx.add(self.embeddings)
            self._faiss_index = idx
        except Exception as exc:
            logger.warning("FAISS unavailable (%s); falling back to numpy dot product.", exc)
            self._faiss_index = None

    def search(
        self,
        query: str,
        top_k: int = RAG_TOP_K,
        cloud_provider: Optional[str] = None,
        topics: Optional[List[str]] = None,
        chunk_types: Optional[List[str]] = None,
        min_score: float = RAG_MIN_SCORE,
    ) -> List[RetrievedChunk]:
        if not self.chunks or self.embeddings is None or len(self.chunks) == 0:
            return []

        q_vec = self._encode([query])[0]

        # Metadata pre-filtering
        candidate_indices = []
        for idx, ch in enumerate(self.chunks):
            if cloud_provider:
                ch_prov = str(ch.get("cloud_provider", "all")).lower()
                if ch_prov not in (cloud_provider.lower(), "all"):
                    continue
            if topics:
                if str(ch.get("topic", "")).lower() not in {t.lower() for t in topics}:
                    continue
            if chunk_types:
                if str(ch.get("chunk_type", "")).lower() not in {ct.lower() for ct in chunk_types}:
                    continue
            candidate_indices.append(idx)

        # If strict topic filter yields too few, relax topic while keeping provider filter
        if not candidate_indices and cloud_provider:
            for idx, ch in enumerate(self.chunks):
                ch_prov = str(ch.get("cloud_provider", "all")).lower()
                if ch_prov in (cloud_provider.lower(), "all"):
                    candidate_indices.append(idx)

        if not candidate_indices:
            candidate_indices = list(range(len(self.chunks)))

        if self._faiss_index is not None and len(candidate_indices) == len(self.chunks):
            scores, idxs = self._faiss_index.search(q_vec.reshape(1, -1), min(top_k, len(self.chunks)))
            scored_pairs = [(int(i), float(s)) for i, s in zip(idxs[0], scores[0]) if i >= 0]
        else:
            sub_emb = self.embeddings[candidate_indices]
            sims = sub_emb @ q_vec
            order = np.argsort(-sims)[:top_k]
            scored_pairs = [(candidate_indices[int(pos)], float(sims[int(pos)])) for pos in order]

        results: List[RetrievedChunk] = []
        for idx, score in scored_pairs:
            if score < min_score:
                continue
            ch = self.chunks[idx]
            results.append(
                RetrievedChunk(
                    chunk_id=ch["chunk_id"],
                    text=ch["text"],
                    title=ch["title"],
                    source_ref=ch["source_ref"],
                    chunk_type=ch["chunk_type"],
                    score=round(score, 4),
                )
            )
        return results


def get_rag_index() -> ThreatIntelIndex:
    global _CACHED_INDEX
    with _INDEX_LOCK:
        if _CACHED_INDEX is None:
            _CACHED_INDEX = ThreatIntelIndex()
        return _CACHED_INDEX


def get_kb_version() -> str:
    try:
        return get_rag_index().kb_version
    except Exception:
        return "0.0.0"


def build_rag_query(event: SuspiciousEvent) -> str:
    parts = [event.threat_type, event.cloud_provider, event.resource]
    if event.event_name:
        parts.append(event.event_name)
    if event.reason:
        parts.extend(event.reason[:2])
    return " ".join(str(p) for p in parts if p)


def _topics_for_event(event: SuspiciousEvent) -> Optional[List[str]]:
    if event.model_label == "brute_force":
        return ["brute_force", "valid_accounts", "incident_handling"]
    if event.model_label == "unauthorized_access":
        return ["unauthorized_access", "credential_access", "api_abuse", "incident_handling"]
    return None


def retrieve_context(
    event: SuspiciousEvent,
    top_k: int = RAG_TOP_K,
    index: Optional[ThreatIntelIndex] = None,
) -> RetrievedContext:
    """
    Retrieves top-k relevant threat-intelligence chunks for a SuspiciousEvent.
    """
    query = build_rag_query(event)
    rag_index = index or get_rag_index()
    chunks = rag_index.search(
        query=query,
        top_k=top_k,
        cloud_provider=event.cloud_provider,
        topics=_topics_for_event(event),
    )
    return RetrievedContext(query=query, chunks=chunks)
