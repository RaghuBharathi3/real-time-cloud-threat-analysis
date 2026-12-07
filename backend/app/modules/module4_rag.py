# Module 4: RAG-Based Threat Intelligence (Phase 1 Stub)
from ..schemas import RetrievedContext, SuspiciousEvent


def get_threat_intelligence_context(threat_type: str) -> str:
    """
    Legacy placeholder preserved for backward compatibility.
    """
    return f"[Module 4 Placeholder] No threat intelligence data found for '{threat_type}'."


def retrieve_context(event: SuspiciousEvent, top_k: int = 3) -> RetrievedContext:
    """
    Phase 1 stub returning an empty RetrievedContext matching the Module 4 contract.
    Real SentenceTransformers + FAISS retrieval will be implemented in Phase 3.
    """
    query_parts = [event.threat_type, event.cloud_provider, event.resource]
    if event.event_name:
        query_parts.append(event.event_name)
    return RetrievedContext(
        query=" ".join(str(p) for p in query_parts if p),
        chunks=[],
    )
