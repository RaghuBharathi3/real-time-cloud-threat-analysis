import json
import os
import sys
import pytest
from pydantic import ValidationError

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.schemas import (
    AnalystDecision,
    ContextualAnalysis,
    RecommendationItem,
    RetrievedChunk,
    RetrievedContext,
    RiskAssessment,
    SourceClaim,
    SuspiciousEvent,
)
from app.modules.module1_event_collection import validate_security_event
from app.modules.pipeline_stub import run_stub_pipeline


def test_schemas_valid_roundtrip():
    ev = SuspiciousEvent(
        event_id="EVT-1",
        timestamp="2026-12-01T10:00:00Z",
        cloud_provider="aws",
        event_type="login",
        event_name="ConsoleLogin",
        user_id="alice",
        resource="cloud_console",
        ip_address="1.2.3.4",
        location="Unknown",
        location_status="unknown",
        features={"failed_attempts": 9},
        threat_type="Possible Brute-Force Activity",
        model_label="brute_force",
        confidence=0.95,
        reason=["Multiple failed attempts"],
    )
    assert ev.event_name == "ConsoleLogin"
    assert ev.location_status == "unknown"

    ctx = RetrievedContext(
        query="brute_force aws",
        chunks=[
            RetrievedChunk(
                chunk_id="mitre-t1110",
                text="Brute force credential attack",
                title="MITRE T1110",
                source_ref="https://attack.mitre.org/techniques/T1110/",
                chunk_type="attack_technique",
                score=0.88,
            )
        ],
    )
    assert len(ctx.chunks) == 1

    analysis = ContextualAnalysis(
        incident_summary="Repeated failed logins.",
        possible_attack_type="Brute Force",
        explanation="9 failed attempts.",
        facts_from_event=["failed_attempts=9"],
        source_claims=[SourceClaim(claim="T1110 covers brute force", chunk_id="mitre-t1110")],
        hypotheses=["Automated spray"],
        potential_impact="Account takeover",
        investigation_steps=["Check CloudTrail"],
        suggested_next_steps=["Enable MFA"],
        limitations=["No prior login history"],
        confidence_notes=["Confidence 0.95"],
        source_references=["https://attack.mitre.org/techniques/T1110/"],
    )
    assert analysis.source_claims[0].chunk_id == "mitre-t1110"

    risk = RiskAssessment(
        risk_score=75,
        severity="HIGH",
        score_breakdown={"confidence": 19, "failed_attempts": 20},
        recommendations=[RecommendationItem(id="BF-VERIFY-IDENTITY", action="Verify identity", requires_approval=True)],
    )
    assert risk.severity == "HIGH"

    decision = AnalystDecision(
        decision_id="DEC-1",
        alert_id="EVT-1",
        recommendation_id="BF-VERIFY-IDENTITY",
        decision="approved",
        reason="Confirmed suspicious IP",
        analyst_id="usr_admin",
        timestamp="2026-12-01T10:05:00Z",
    )
    assert decision.decision == "approved"


def test_schemas_reject_invalid_values():
    with pytest.raises(ValidationError):
        RiskAssessment(risk_score=120, severity="HIGH")
    with pytest.raises(ValidationError):
        RiskAssessment(risk_score=50, severity="EXTREME")
    with pytest.raises(ValidationError):
        AnalystDecision(
            decision_id="DEC-1",
            alert_id="EVT-1",
            recommendation_id="R-1",
            decision="executed",
            reason="",
            analyst_id="usr_admin",
            timestamp="2026-12-01T10:05:00Z",
        )


def test_stub_pipeline_normal_vs_suspicious():
    normal_raw = {
        "event_id": "EVT-STUB-NORM",
        "timestamp": "2026-12-01T10:00:00Z",
        "cloud_provider": "aws",
        "user_id": "dev_user",
        "event_type": "resource_access",
        "event_name": "GetObject",
        "ip_address": "54.239.28.10",
        "location": "US",
        "failed_attempts": 0,
        "resource": "s3_public_assets",
        "request_frequency": 1,
    }
    norm_out = run_stub_pipeline(normal_raw)
    assert norm_out["prediction"]["threat_status"] == "Normal"
    assert norm_out["suspicious_event"] is None
    assert norm_out["risk_assessment"] is None
    assert norm_out["contextual_analysis"] is None

    suspicious_raw = {
        "event_id": "EVT-STUB-SUSP",
        "timestamp": "2026-12-01T10:01:00Z",
        "cloud_provider": "aws",
        "user_id": "sec_intruder",
        "event_type": "login",
        "event_name": "ConsoleLogin",
        "ip_address": "198.51.100.42",
        "location": "RU",
        "failed_attempts": 10,
        "resource": "cloud_console",
        "request_frequency": 15,
    }
    susp_out = run_stub_pipeline(suspicious_raw)
    assert susp_out["prediction"]["threat_status"] == "Suspicious"
    assert isinstance(susp_out["suspicious_event"], SuspiciousEvent)
    assert susp_out["suspicious_event"].event_name == "ConsoleLogin"
    assert susp_out["suspicious_event"].location_status == "known"
    assert isinstance(susp_out["risk_assessment"], RiskAssessment)
    assert isinstance(susp_out["retrieved_context"], RetrievedContext)
    assert isinstance(susp_out["contextual_analysis"], ContextualAnalysis)
    assert susp_out["ai_error"] is None


def test_stub_pipeline_preserves_risk_on_ai_failure(monkeypatch):
    import app.modules.pipeline_stub as ps

    def boom(_event):
        raise RuntimeError("RAG unavailable")

    monkeypatch.setattr(ps, "retrieve_context", boom)
    suspicious_raw = {
        "event_id": "EVT-STUB-FAIL",
        "timestamp": "2026-12-01T10:02:00Z",
        "cloud_provider": "aws",
        "user_id": "sec_intruder",
        "event_type": "login",
        "event_name": "ConsoleLogin",
        "ip_address": "198.51.100.42",
        "location": "RU",
        "failed_attempts": 10,
        "resource": "cloud_console",
        "request_frequency": 15,
    }
    out = ps.run_stub_pipeline(suspicious_raw)
    assert isinstance(out["risk_assessment"], RiskAssessment)
    assert out["contextual_analysis"] is None
    assert "RAG unavailable" in out["ai_error"]


def test_phase2_scenarios_file_valid_and_unlabelled():
    path = os.path.join(os.path.dirname(__file__), "..", "data", "scenarios", "phase2_severity_scenarios.json")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    scenarios = data["scenarios"]
    assert len(scenarios) >= 20
    for item in scenarios:
        assert item["expected_severity"] in ("", "TO_BE_LABELLED_BY_TEAM")
        evt = validate_security_event(item["event"])
        assert evt.event_name is not None
