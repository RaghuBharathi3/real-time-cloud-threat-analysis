"""
Retrieval evaluation script for Module 4 (SentenceTransformers + FAISS).
Computes hit@3 on relevant queries and false-confident match rate on irrelevant queries.
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.modules.module4_rag import get_rag_index


def evaluate_retrieval(eval_path: str = "data/kb/rag_eval_queries.json", top_k: int = 3) -> dict:
    with open(eval_path, "r", encoding="utf-8") as f:
        queries = json.load(f)["queries"]

    index = get_rag_index()
    relevant_total = 0
    relevant_hits = 0
    irrelevant_total = 0
    false_confident = 0

    details = []
    for q in queries:
        results = index.search(
            query=q["query"],
            top_k=top_k,
            cloud_provider=q.get("cloud_provider"),
            topics=q.get("topics"),
        )
        returned_ids = [r.chunk_id for r in results]
        if q.get("is_irrelevant"):
            irrelevant_total += 1
            if len(results) > 0:
                false_confident += 1
            details.append({"id": q["id"], "irrelevant": True, "returned": returned_ids, "scores": [r.score for r in results]})
        else:
            relevant_total += 1
            expected = set(q.get("expected_chunk_ids", []))
            hit = any(cid in expected for cid in returned_ids)
            if hit:
                relevant_hits += 1
            details.append({"id": q["id"], "irrelevant": False, "hit": hit, "returned": returned_ids, "scores": [r.score for r in results]})

    hit_at_3 = relevant_hits / relevant_total if relevant_total else 0.0
    return {
        "kb_version": index.kb_version,
        "num_chunks": len(index.chunks),
        "relevant_total": relevant_total,
        "relevant_hits": relevant_hits,
        "hit_at_3": round(hit_at_3, 4),
        "irrelevant_total": irrelevant_total,
        "false_confident_matches": false_confident,
        "details": details,
    }


if __name__ == "__main__":
    report = evaluate_retrieval()
    print(json.dumps(report, indent=2))
