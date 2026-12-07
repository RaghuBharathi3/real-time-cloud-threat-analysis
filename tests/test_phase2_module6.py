import os
import sys
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.config import RISK_BANDS, RISK_WEIGHTS
from app.db import AlertRiskAssessment, AnalystDecisionRecord, AuditLog, SecurityAlert, SessionLocal
from app.main import app
from app.modules.module6_risk_response import assess_risk, calculate_risk_score
from app.schemas import SuspiciousEvent

client = TestClient(app)


def test_risk_weights_total_100_and_all_bands_reachable():
    assert sum(RISK_WEIGHTS.values()) == 100
    assert RISK_BANDS["LOW"] == (0, 29)
    assert RISK_BANDS["MEDIUM"] == (30, 59)
    assert RISK_BANDS["HIGH"] == (60, 79)
    assert RISK_BANDS["CRITICAL"] == (80, 100)

    low = calculate_risk_score("normal", 0.99, {"failed_attempts": 0, "request_frequency": 1, "is_sensitive_resource": 0, "is_unusual_location": 0})
    med = calculate_risk_score("brute_force", 0.75, {"failed_attempts": 5, "request_frequency": 5, "is_sensitive_resource": 0, "is_unusual_location": 0})
    high = calculate_risk_score("unauthorized_access", 0.90, {"failed_attempts": 0, "request_frequency": 25, "is_sensitive_resource": 1, "is_unusual_location": 0})
    crit = calculate_risk_score("unauthorized_access", 0.95, {"failed_attempts": 2, "request_frequency": 30, "is_sensitive_resource": 1, "is_unusual_location": 1})

    assert low["severity"] == "LOW"
    assert med["severity"] == "MEDIUM"
    assert high["severity"] == "HIGH"
    assert crit["severity"] == "CRITICAL"


def test_unknown_location_adds_zero_risk():
    base_feats = {
        "failed_attempts": 0,
        "request_frequency": 15,
        "is_sensitive_resource": 1,
        "is_unusual_location": 0,
    }
    unusual_feats = {**base_feats, "is_unusual_location": 1}

    r_unknown = calculate_risk_score("unauthorized_access", 0.85, base_feats)
    r_unusual = calculate_risk_score("unauthorized_access", 0.85, unusual_feats)

    assert r_unknown["score_breakdown"]["unusual_location"] == 0
    assert r_unusual["score_breakdown"]["unusual_location"] == 15
    assert r_unusual["risk_score"] - r_unknown["risk_score"] == 15


def test_assess_risk_produces_stable_recommendation_ids():
    ev = SuspiciousEvent(
        event_id="EVT-M6-UNIT",
        timestamp="2026-12-01T10:00:00Z",
        cloud_provider="aws",
        event_type="login",
        event_name="ConsoleLogin",
        user_id="sec_intruder",
        resource="iam_policy_manager",
        ip_address="198.51.100.42",
        location="RU",
        location_status="known",
        features={
            "failed_attempts": 10,
            "request_frequency": 15,
            "is_sensitive_resource": 1,
            "is_unusual_location": 1,
        },
        threat_type="Possible Brute-Force Activity",
        model_label="brute_force",
        confidence=0.95,
        reason=["Multiple failed attempts"],
    )
    res = assess_risk(ev)
    rec_ids = {r.id for r in res.recommendations}
    assert "BF-VERIFY-IDENTITY" in rec_ids
    assert "BF-DISABLE-ACCOUNT" in rec_ids
    assert "LOC-REVIEW-UNUSUAL-ORIGIN" in rec_ids
    disable_rec = next(r for r in res.recommendations if r.id == "BF-DISABLE-ACCOUNT")
    assert disable_rec.requires_approval is True


def test_decision_endpoint_validations_and_history():
    alert_id = "EVT-PHASE2-DEC-01"
    norm_id = "EVT-PHASE2-NORM-01"

    # Cleanup any prior test rows
    db = SessionLocal()
    for eid in (alert_id, norm_id):
        db.query(AnalystDecisionRecord).filter(AnalystDecisionRecord.alert_id == eid).delete()
        db.query(AlertRiskAssessment).filter(AlertRiskAssessment.alert_id == eid).delete()
        db.query(SecurityAlert).filter(SecurityAlert.event_id == eid).delete()
    db.commit()
    db.close()

    # Ingest suspicious event via pipeline
    res_susp = client.post(
        "/api/v1/pipeline/run",
        json={
            "event_id": alert_id,
            "timestamp": "2026-12-01T11:00:00Z",
            "cloud_provider": "aws",
            "user_id": "sec_intruder",
            "event_type": "login",
            "event_name": "ConsoleLogin",
            "ip_address": "198.51.100.42",
            "location": "RU",
            "failed_attempts": 10,
            "resource": "ec2_admin_portal",
            "request_frequency": 15,
        },
        headers={"X-User-ID": "usr_admin"},
    )
    assert res_susp.status_code == 200
    body_susp = res_susp.json()
    assert len(body_susp["recommendations"]) >= 1
    assert "confidence" in body_susp["score_breakdown"]
    rec_id = body_susp["recommendations"][0]["id"]

    # Ingest normal event -> no AlertRiskAssessment created
    res_norm = client.post(
        "/api/v1/pipeline/run",
        json={
            "event_id": norm_id,
            "timestamp": "2026-12-01T11:01:00Z",
            "cloud_provider": "aws",
            "user_id": "dev_user",
            "event_type": "resource_access",
            "event_name": "GetObject",
            "ip_address": "54.239.28.10",
            "location": "US",
            "failed_attempts": 0,
            "resource": "s3_public_assets",
            "request_frequency": 1,
        },
        headers={"X-User-ID": "usr_admin"},
    )
    assert res_norm.status_code == 200
    assert res_norm.json()["recommendations"] == []

    # 1. USER role rejected (403)
    r_403 = client.post(
        f"/api/v1/alerts/{alert_id}/decision",
        json={"recommendation_id": rec_id, "decision": "approved", "reason": "test"},
        headers={"X-User-ID": "usr_free"},
    )
    assert r_403.status_code == 403

    # 2. Nonexistent alert rejected (404)
    r_404 = client.post(
        "/api/v1/alerts/DOES-NOT-EXIST/decision",
        json={"recommendation_id": rec_id, "decision": "approved", "reason": "test"},
        headers={"X-User-ID": "usr_pro"},
    )
    assert r_404.status_code == 404

    # 3. Normal alert ineligible (400)
    r_norm_dec = client.post(
        f"/api/v1/alerts/{norm_id}/decision",
        json={"recommendation_id": rec_id, "decision": "approved", "reason": "test"},
        headers={"X-User-ID": "usr_pro"},
    )
    assert r_norm_dec.status_code == 400

    # 4. Recommendation not belonging to alert rejected (400)
    r_wrong_rec = client.post(
        f"/api/v1/alerts/{alert_id}/decision",
        json={"recommendation_id": "UA-ROTATE-CREDENTIALS", "decision": "approved", "reason": "test"},
        headers={"X-User-ID": "usr_pro"},
    )
    assert r_wrong_rec.status_code == 400

    # 5. Blank reason rejected (400)
    r_blank = client.post(
        f"/api/v1/alerts/{alert_id}/decision",
        json={"recommendation_id": rec_id, "decision": "approved", "reason": "   "},
        headers={"X-User-ID": "usr_pro"},
    )
    assert r_blank.status_code == 400

    # 6. Valid decision by ANALYST
    r_ok = client.post(
        f"/api/v1/alerts/{alert_id}/decision",
        json={"recommendation_id": rec_id, "decision": "approved", "reason": "Verified brute force from RU"},
        headers={"X-User-ID": "usr_pro"},
    )
    assert r_ok.status_code == 200
    assert "no action was executed" in r_ok.json()["note"].lower()

    # 7. Duplicate decision rejected (409)
    r_dup = client.post(
        f"/api/v1/alerts/{alert_id}/decision",
        json={"recommendation_id": rec_id, "decision": "rejected", "reason": "changed mind"},
        headers={"X-User-ID": "usr_pro"},
    )
    assert r_dup.status_code == 409

    # 8. Explicit change keeps history
    r_change = client.post(
        f"/api/v1/alerts/{alert_id}/decision",
        json={"recommendation_id": rec_id, "decision": "rejected", "reason": "False alarm after check", "change_decision": True},
        headers={"X-User-ID": "usr_admin"},
    )
    assert r_change.status_code == 200

    db = SessionLocal()
    rows = db.query(AnalystDecisionRecord).filter(AnalystDecisionRecord.alert_id == alert_id).all()
    assert len(rows) == 2
    assert sum(1 for r in rows if r.is_active == 1) == 1
    audit = db.query(AuditLog).filter(AuditLog.action == "ANALYST_DECISION").all()
    assert len(audit) >= 2
    # Cleanup test rows
    for eid in (alert_id, norm_id):
        db.query(AnalystDecisionRecord).filter(AnalystDecisionRecord.alert_id == eid).delete()
        db.query(AlertRiskAssessment).filter(AlertRiskAssessment.alert_id == eid).delete()
        db.query(SecurityAlert).filter(SecurityAlert.event_id == eid).delete()
    db.commit()
    db.close()
