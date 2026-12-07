"""
Module 6: Deterministic Risk Scoring, Recommendation Rule Table, and Analyst Approval Records.
Weights and severity bands are loaded from app.config (totaling 100).
Nothing consequential executes automatically; approvals are strictly audit records.
"""
from typing import Any, Dict, List, Optional
from ..config import RISK_BANDS, RISK_WEIGHTS
from ..schemas import RecommendationItem, RiskAssessment, SuspiciousEvent

# Deterministic recommendation rule table with stable IDs.
# Consequential actions have requires_approval=True and are never auto-executed.
RECOMMENDATION_RULES: Dict[str, List[Dict[str, Any]]] = {
    "brute_force": [
        {
            "id": "BF-INVESTIGATE-FAILURES",
            "action": "Investigate repeated authentication failures and source IP history.",
            "requires_approval": False,
            "min_severity": "LOW",
        },
        {
            "id": "BF-VERIFY-IDENTITY",
            "action": "Verify the account owner's identity out-of-band before restricting access.",
            "requires_approval": False,
            "min_severity": "LOW",
        },
        {
            "id": "BF-DISABLE-ACCOUNT",
            "action": "Temporarily disable or lock the targeted IAM user account.",
            "requires_approval": True,
            "min_severity": "MEDIUM",
        },
        {
            "id": "BF-BLOCK-SOURCE-IP",
            "action": "Block offending source IP address at the cloud perimeter/WAF.",
            "requires_approval": True,
            "min_severity": "HIGH",
        },
    ],
    "unauthorized_access": [
        {
            "id": "UA-REVIEW-SENSITIVE-ACCESS",
            "action": "Review access permissions and audit trail for the targeted sensitive resource.",
            "requires_approval": False,
            "min_severity": "LOW",
        },
        {
            "id": "UA-INVESTIGATE-API-BURST",
            "action": "Investigate unusually frequent API requests from this principal.",
            "requires_approval": False,
            "min_severity": "LOW",
        },
        {
            "id": "UA-ROTATE-CREDENTIALS",
            "action": "Rotate access keys, secrets, or tokens associated with the principal.",
            "requires_approval": True,
            "min_severity": "MEDIUM",
        },
        {
            "id": "UA-REVOKE-SESSIONS",
            "action": "Revoke active IAM sessions and enforce least-privilege policy.",
            "requires_approval": True,
            "min_severity": "HIGH",
        },
    ],
}

LOCATION_RECOMMENDATION_RULE = {
    "id": "LOC-REVIEW-UNUSUAL-ORIGIN",
    "action": "Review activity originating from an unusual geographic location.",
    "requires_approval": False,
}

_SEVERITY_ORDER = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}


def _severity_from_score(risk_score: int) -> str:
    for band_name, (low, high) in RISK_BANDS.items():
        if low <= risk_score <= high:
            return band_name
    return "CRITICAL" if risk_score >= 80 else "LOW"


def calculate_risk_score(
    prediction: str,
    confidence: float,
    features: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Deterministic, explainable risk scoring engine (0-100) using RISK_WEIGHTS (sum=100).
    Unknown location has is_unusual_location=0 and contributes 0 points.
    """
    w = RISK_WEIGHTS
    conf = max(0.0, min(1.0, float(confidence)))
    failed_attempts = max(0, int(features.get("failed_attempts", 0) or 0))
    request_frequency = max(1, int(features.get("request_frequency", 1) or 1))
    is_sensitive = int(bool(features.get("is_sensitive_resource", 0)))
    is_unusual = int(bool(features.get("is_unusual_location", 0)))

    if prediction == "normal":
        # Confidently normal events should not be penalized for high ML confidence.
        breakdown = {
            "confidence": 0,
            "category": 0,
            "failed_attempts": min(10, failed_attempts * 3) if failed_attempts > 0 else 0,
            "request_frequency": min(10, max(0, request_frequency - 5)) if request_frequency > 5 else 0,
            "sensitive_resource": 5 if is_sensitive else 0,
            "unusual_location": 4 if is_unusual else 0,
        }
        risk_score = min(29, sum(breakdown.values()))
    elif prediction in ("brute_force", "unauthorized_access"):
        conf_pts = round(conf * w["confidence"])
        cat_pts = w["category"]
        fail_pts = min(w["failed_attempts"], failed_attempts * 2) if failed_attempts > 0 else 0
        freq_pts = (
            min(w["request_frequency"], round((request_frequency - 1) * w["request_frequency"] / 25))
            if request_frequency > 2
            else 0
        )
        sens_pts = w["sensitive_resource"] if is_sensitive else 0
        loc_pts = w["unusual_location"] if is_unusual else 0

        breakdown = {
            "confidence": conf_pts,
            "category": cat_pts,
            "failed_attempts": fail_pts,
            "request_frequency": freq_pts,
            "sensitive_resource": sens_pts,
            "unusual_location": loc_pts,
        }
        risk_score = max(0, min(100, sum(breakdown.values())))
    else:
        breakdown = {
            "confidence": 0,
            "category": 0,
            "failed_attempts": 0,
            "request_frequency": 0,
            "sensitive_resource": 0,
            "unusual_location": 0,
        }
        risk_score = 30

    severity = _severity_from_score(risk_score)
    return {
        "risk_score": risk_score,
        "severity": severity,
        "score_breakdown": breakdown,
    }


def build_recommendations(
    model_label: str,
    severity: str,
    features: Dict[str, Any],
) -> List[RecommendationItem]:
    """
    Returns deterministic RecommendationItems from the rule table with stable IDs.
    """
    rules = RECOMMENDATION_RULES.get(model_label, [])
    sev_rank = _SEVERITY_ORDER.get(severity, 0)
    items: List[RecommendationItem] = []

    for rule in rules:
        min_rank = _SEVERITY_ORDER.get(rule.get("min_severity", "LOW"), 0)
        if sev_rank >= min_rank:
            items.append(
                RecommendationItem(
                    id=rule["id"],
                    action=rule["action"],
                    requires_approval=bool(rule["requires_approval"]),
                )
            )

    if int(bool(features.get("is_unusual_location", 0))) == 1:
        items.append(
            RecommendationItem(
                id=LOCATION_RECOMMENDATION_RULE["id"],
                action=LOCATION_RECOMMENDATION_RULE["action"],
                requires_approval=bool(LOCATION_RECOMMENDATION_RULE["requires_approval"]),
            )
        )

    return items


def assess_risk(event: SuspiciousEvent) -> RiskAssessment:
    """
    Module 6 entrypoint: computes deterministic RiskAssessment for a SuspiciousEvent.
    """
    scored = calculate_risk_score(event.model_label, event.confidence, event.features)
    recs = build_recommendations(event.model_label, scored["severity"], event.features)
    return RiskAssessment(
        risk_score=scored["risk_score"],
        severity=scored["severity"],
        score_breakdown=scored["score_breakdown"],
        recommendations=recs,
    )


def assess_risk_stub(
    event: SuspiciousEvent,
    base_risk: Optional[Dict[str, Any]] = None,
) -> RiskAssessment:
    """
    Backward-compatible alias kept for Phase 1 stub callers.
    """
    return assess_risk(event)


def get_response_recommendation(threat_label: str) -> dict:
    """
    Legacy helper preserved for backward compatibility.
    """
    recs = build_recommendations(threat_label, "HIGH", {})
    return {
        "recommended_actions": [r.model_dump() for r in recs],
        "analyst_approval_required": any(r.requires_approval for r in recs),
        "status": "Active",
    }
