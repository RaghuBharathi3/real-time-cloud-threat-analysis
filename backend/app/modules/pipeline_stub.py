"""
Phase 1 stubbed end-to-end pipeline (M1 -> M2 -> M3 -> M6 -> M4 -> M5)
using shared Pydantic contracts in backend/app/schemas.py.
"""
import logging
from typing import Any, Dict, Optional

from ..schemas import ContextualAnalysis, RetrievedContext, RiskAssessment, SuspiciousEvent
from .module1_event_collection import validate_security_event
from .module2_preprocessing import preprocess_single_event
from .module3_threat_detection import predict_threat
from .module4_rag import retrieve_context
from .module5_llm_analysis import analyze_suspicious_event
from .module6_risk_response import assess_risk_stub

logger = logging.getLogger(__name__)


def run_stub_pipeline(raw_event: Dict[str, Any]) -> Dict[str, Any]:
    """
    Executes the Phase 1 stubbed pipeline:
      - Normal events stop after Module 3.
      - Suspicious events produce RiskAssessment (inline) before optional M4/M5.
      - M4/M5 failures do not undo the RiskAssessment result.
    """
    validated = validate_security_event(raw_event)
    features = preprocess_single_event(validated)
    prediction = predict_threat(features, resource_name=validated.resource)

    if prediction.get("threat_status") != "Suspicious":
        return {
            "event": validated,
            "features": features,
            "prediction": prediction,
            "suspicious_event": None,
            "risk_assessment": None,
            "retrieved_context": None,
            "contextual_analysis": None,
            "ai_error": None,
        }

    suspicious = SuspiciousEvent(
        event_id=validated.event_id,
        timestamp=validated.timestamp,
        cloud_provider=validated.cloud_provider,
        event_type=validated.event_type,
        event_name=validated.event_name,
        user_id=validated.user_id,
        resource=validated.resource,
        ip_address=validated.ip_address,
        location=validated.location,
        location_status=features.get("location_status", "unknown"),
        features=features,
        threat_type=prediction["threat_type"],
        model_label=prediction.get("model_label", "unknown"),
        confidence=float(prediction["confidence"]),
        reason=list(prediction.get("reason", [])),
    )

    risk: RiskAssessment = assess_risk_stub(suspicious, base_risk=prediction)

    retrieved: Optional[RetrievedContext] = None
    analysis: Optional[ContextualAnalysis] = None
    ai_error: Optional[str] = None
    try:
        retrieved = retrieve_context(suspicious)
        analysis = analyze_suspicious_event(suspicious, retrieved, risk=risk)
    except Exception as exc:
        ai_error = str(exc)
        logger.warning("Stub AI stage failed for %s (risk assessment preserved): %s", validated.event_id, exc)

    return {
        "event": validated,
        "features": features,
        "prediction": prediction,
        "suspicious_event": suspicious,
        "risk_assessment": risk,
        "retrieved_context": retrieved,
        "contextual_analysis": analysis,
        "ai_error": ai_error,
    }
