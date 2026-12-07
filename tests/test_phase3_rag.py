import json
import os
import sys
import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.modules.module4_rag import ThreatIntelIndex, retrieve_context
from app.schemas import RetrievedContext, SuspiciousEvent


def _deterministic_embed(texts):
    """Lightweight bag-of-keywords embedder for fast, offline unit testing."""
    vocab = [
        "brute", "force", "login", "consolelogin", "aws", "azure", "keyvault",
        "gcp", "kms", "oci", "vault", "s3", "iam", "mitigation", "mfa",
    ]
    vecs = []
    for t in texts:
        tl = t.lower()
        v = [1.0 if kw in tl else 0.0 for kw in vocab]
        vecs.append(v)
    return np.asarray(vecs, dtype="float32")


def test_kb_json_schema_and_chunk_count():
    kb_path = os.path.join(os.path.dirname(__file__), "..", "data", "kb", "threat_intel_kb.json")
    with open(kb_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    assert "kb_version" in data
    chunks = data["chunks"]
    assert 30 <= len(chunks) <= 60
    seen_ids = set()
    for ch in chunks:
        assert ch["chunk_id"] not in seen_ids
        seen_ids.add(ch["chunk_id"])
        assert ch["source_ref"]
        assert ch["chunk_type"] in {"attack_technique", "investigation", "mitigation"}
        assert ch["topic"]
        assert ch["cloud_provider"] in {"aws", "azure", "gcp", "oci", "all"}


def test_rag_metadata_filtering_and_top3():
    kb_path = os.path.join(os.path.dirname(__file__), "..", "data", "kb", "threat_intel_kb.json")
    idx = ThreatIntelIndex(kb_path=kb_path, embed_fn=_deterministic_embed)
    ev = SuspiciousEvent(
        event_id="EVT-RAG-1",
        timestamp="2026-12-01T10:00:00Z",
        cloud_provider="aws",
        event_type="login",
        event_name="ConsoleLogin",
        user_id="sec_intruder",
        resource="cloud_console",
        ip_address="198.51.100.42",
        location="RU",
        location_status="known",
        features={"failed_attempts": 10},
        threat_type="Possible Brute-Force Activity",
        model_label="brute_force",
        confidence=0.95,
        reason=["Multiple failed authentication attempts"],
    )
    ctx = retrieve_context(ev, top_k=3, index=idx)
    assert isinstance(ctx, RetrievedContext)
    assert 1 <= len(ctx.chunks) <= 3
    assert any("aws" in c.chunk_id or "brute" in c.chunk_id for c in ctx.chunks)


def test_rag_irrelevant_query_returns_empty():
    kb_path = os.path.join(os.path.dirname(__file__), "..", "data", "kb", "threat_intel_kb.json")
    idx = ThreatIntelIndex(kb_path=kb_path, embed_fn=_deterministic_embed)
    results = idx.search(query="chocolate cake recipe baking", top_k=3, min_score=0.25)
    assert results == []


def test_rag_missing_kb_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        ThreatIntelIndex(kb_path=str(tmp_path / "missing_kb.json"), embed_fn=_deterministic_embed)
