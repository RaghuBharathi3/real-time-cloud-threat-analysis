import json
import os
import sys
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.db import AlertAnalysis, SessionLocal, reset_stuck_analyses
from app.modules.module5_llm_analysis import (
    ClientRateLimiter,
    GroqProvider,
    MockProvider,
    ProviderTimeoutError,
    RateLimitExceededError,
    analyze_with_fallback,
    get_or_run_alert_analysis,
    validate_contextual_analysis,
)
from app.schemas import RetrievedChunk, RetrievedContext, SuspiciousEvent


def _make_event(event_id="EVT-LLM-1", user_id="sec_intruder", resource="ec2_admin_portal"):
    return SuspiciousEvent(
        event_id=event_id,
        timestamp="2026-12-07T10:00:00Z",
        cloud_provider="aws",
        event_type="login",
        event_name="ConsoleLogin",
        user_id=user_id,
        resource=resource,
        ip_address="198.51.100.42",
        location="RU",
        location_status="known",
        features={"failed_attempts": 10, "request_frequency": 15},
        threat_type="Possible Brute-Force Activity",
        model_label="brute_force",
        confidence=0.95,
        reason=["Multiple failed authentication attempts detected (10)"],
    )


def _make_context():
    return RetrievedContext(
        query="brute_force aws",
        chunks=[
            RetrievedChunk(
                chunk_id="mitre-t1110-brute-force",
                text="Brute force attacks guess credentials.",
                title="MITRE T1110",
                source_ref="https://attack.mitre.org/techniques/T1110/",
                chunk_type="attack_technique",
                score=0.80,
            )
        ],
    )


def test_client_rate_limiter_enforces_rpm_and_tpm():
    limiter = ClientRateLimiter(rpm_limit=2, tpm_limit=500)
    limiter.check_and_record(200)
    limiter.check_and_record(200)
    with pytest.raises(RateLimitExceededError):
        limiter.check_and_record(50)

    tpm_limiter = ClientRateLimiter(rpm_limit=10, tpm_limit=300)
    tpm_limiter.check_and_record(250)
    with pytest.raises(RateLimitExceededError):
        tpm_limiter.check_and_record(100)


def test_missing_api_key_falls_back_gracefully():
    ev = _make_event()
    ctx = _make_context()
    provider = GroqProvider(api_key="")
    analysis, status, model_used, err = analyze_with_fallback(ev, ctx, provider=provider)
    assert status == "fallback"
    assert model_used == "rule_fallback"
    assert "GROQ_API_KEY" in err
    assert any("Fallback" in lim for lim in analysis.limitations)


def test_429_and_timeout_trigger_fallback_chain():
    ev = _make_event()
    ctx = _make_context()
    valid_json = json.dumps({
        "incident_summary": "Repeated failed logins on ec2_admin_portal.",
        "possible_attack_type": "Possible Brute-Force Activity",
        "explanation": "10 failed login attempts from RU.",
        "facts_from_event": ["user_id=sec_intruder", "resource=ec2_admin_portal"],
        "source_claims": [{"claim": "Matches T1110 brute force.", "chunk_id": "mitre-t1110-brute-force"}],
        "hypotheses": ["Automated password guessing attempt."],
        "potential_impact": "Unauthorized console access if credentials are weak.",
        "investigation_steps": ["Check CloudTrail ConsoleLogin response."],
        "suggested_next_steps": ["Enforce MFA."],
        "limitations": ["Single event view."],
        "confidence_notes": ["High confidence from M3."],
        "source_references": ["https://attack.mitre.org/techniques/T1110/"],
    })

    def handler(_sys, _usr, model, _max):
        if model == "m1":
            raise RateLimitExceededError("429 on m1", retry_after=2)
        if model == "m2":
            raise ProviderTimeoutError("timeout on m2")
        return valid_json

    mock = MockProvider(handler=handler)
    analysis, status, model_used, err = analyze_with_fallback(
        ev, ctx, provider=mock, models=["m1", "m2", "m3"]
    )
    assert status == "completed"
    assert model_used == "m3"
    assert err is None
    assert analysis.source_claims[0].chunk_id == "mitre-t1110-brute-force"


def test_malformed_json_and_validation_guards_retry_then_fallback():
    ev = _make_event()
    ctx = _make_context()

    # 1. Unretrieved chunk_id rejected
    bad_chunk = json.dumps({
        "incident_summary": "Summary",
        "possible_attack_type": "Brute Force",
        "explanation": "Expl",
        "facts_from_event": ["user_id=sec_intruder"],
        "source_claims": [{"claim": "Fake", "chunk_id": "nonexistent-chunk"}],
        "hypotheses": [],
        "potential_impact": "Impact",
        "investigation_steps": [],
        "suggested_next_steps": [],
        "limitations": ["Lim"],
        "confidence_notes": [],
        "source_references": [],
    })
    with pytest.raises(ValueError, match="unretrieved chunk_id"):
        validate_contextual_analysis(bad_chunk, ev, ctx)

    # 2. Keyword guard rejects unsupported breach claim
    bad_breach = json.dumps({
        "incident_summary": "This is a confirmed breach.",
        "possible_attack_type": "Brute Force",
        "explanation": "Expl",
        "facts_from_event": ["user_id=sec_intruder"],
        "source_claims": [],
        "hypotheses": [],
        "potential_impact": "Impact",
        "investigation_steps": [],
        "suggested_next_steps": [],
        "limitations": ["Lim"],
        "confidence_notes": [],
        "source_references": [],
    })
    with pytest.raises(ValueError, match="Unsupported outcome"):
        validate_contextual_analysis(bad_breach, ev, ctx)

    # 3. Ungrounded facts_from_event rejected
    bad_fact = json.dumps({
        "incident_summary": "Summary",
        "possible_attack_type": "Brute Force",
        "explanation": "Expl",
        "facts_from_event": ["user_id=completely_invented_actor"],
        "source_claims": [],
        "hypotheses": [],
        "potential_impact": "Impact",
        "investigation_steps": [],
        "suggested_next_steps": [],
        "limitations": ["Lim"],
        "confidence_notes": [],
        "source_references": [],
    })
    with pytest.raises(ValueError, match="does not match any real event field"):
        validate_contextual_analysis(bad_fact, ev, ctx)

    # 4. Malformed JSON retries once per model then falls back
    mock = MockProvider(handler=lambda *args: "{bad json")
    analysis, status, model_used, err = analyze_with_fallback(ev, ctx, provider=mock, models=["m1"])
    assert len(mock.calls) == 2
    assert status == "fallback"
    assert "Validation/JSON error" in err


def test_alert_analysis_cache_versioning_and_startup_reset(monkeypatch):
    import app.modules.module5_llm_analysis as m5

    db = SessionLocal()
    for eid in ("EVT-CACHE-LOW", "EVT-CACHE-HIGH", "EVT-STUCK-1"):
        db.query(AlertAnalysis).filter(AlertAnalysis.alert_id == eid).delete()
    db.commit()

    # 1. LOW/MEDIUM -> not_required
    low_res = get_or_run_alert_analysis(db, _make_event("EVT-CACHE-LOW"), severity="LOW", provider=MockProvider())
    assert low_res["status"] == "not_required"

    # 2. HIGH -> runs once, second call hits cache
    mock = MockProvider()
    monkeypatch.setattr(m5, "get_kb_version", lambda: "1.0.0")
    monkeypatch.setattr(m5, "retrieve_context", lambda ev: _make_context())
    high_1 = get_or_run_alert_analysis(db, _make_event("EVT-CACHE-HIGH"), severity="HIGH", provider=mock)
    assert high_1["status"] == "completed"
    assert high_1["cached"] is False
    assert len(mock.calls) == 1

    high_2 = get_or_run_alert_analysis(db, _make_event("EVT-CACHE-HIGH"), severity="HIGH", provider=mock)
    assert high_2["cached"] is True
    assert len(mock.calls) == 1  # Not called again

    # 3. Changing kb_version invalidates cache
    monkeypatch.setattr(m5, "get_kb_version", lambda: "2.0.0")
    high_3 = get_or_run_alert_analysis(db, _make_event("EVT-CACHE-HIGH"), severity="HIGH", provider=mock)
    assert high_3["cached"] is False
    assert len(mock.calls) == 2

    # 4. Startup reset of in_progress -> pending
    db.add(AlertAnalysis(alert_id="EVT-STUCK-1", status="in_progress", attempts=1))
    db.commit()
    reset_stuck_analyses()
    db.expire_all()
    stuck_row = db.query(AlertAnalysis).filter(AlertAnalysis.alert_id == "EVT-STUCK-1").first()
    assert stuck_row.status == "pending"

    for eid in ("EVT-CACHE-LOW", "EVT-CACHE-HIGH", "EVT-STUCK-1"):
        db.query(AlertAnalysis).filter(AlertAnalysis.alert_id == eid).delete()
    db.commit()
    db.close()
