# Module 6: Response Recommendation & Approval (Phase 1 Stub)
from typing import Any, Dict, Optional
from ..schemas import RecommendationItem, RiskAssessment, SuspiciousEvent


def get_response_recommendation(threat_label: str) -> dict:
    """
    Legacy placeholder preserved for backward compatibility.
    """
    return {
        "recommended_actions": [],
        "analyst_approval_required": True,
        "status": "Pending Module 6 Implementation",
    }


def assess_risk_stub(
    event: SuspiciousEvent,
    base_risk: Optional[Dict[str, Any]] = None,
) -> RiskAssessment:
    """
    Phase 1 stub returning a RiskAssessment contract.
    Real deterministic scoring (weights=100) and rule-table recommendations come in Phase 2.
    """
    score = int((base_risk or {}).get("risk_score", 50))
    score = max(0, min(100, score))
    severity = str((base_risk or {}).get("severity", "MEDIUM")).upper()
    if severity not in {"LOW", "MEDIUM", "HIGH", "CRITICAL"}:
        severity = "MEDIUM"

    return RiskAssessment(
        risk_score=score,
        severity=severity,
        score_breakdown={"stub_score": score},
        recommendations=[
            RecommendationItem(
                id="STUB-REVIEW-ALERT",
                action=f"Review {event.threat_type} on {event.resource} (stub).",
                requires_approval=False,
            )
        ],
    )
