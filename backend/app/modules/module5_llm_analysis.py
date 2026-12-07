# Module 5: LLM-Based Threat Analysis (Phase 1 Stub)
from typing import Optional
from ..schemas import ContextualAnalysis, RetrievedContext, RiskAssessment, SuspiciousEvent


def generate_llm_analysis(event_data: dict, threat_prediction: dict, intel_context: str) -> str:
    """
    Legacy placeholder preserved for backward compatibility.
    """
    return "[Module 5 Placeholder] LLM threat analysis model is currently inactive."


def analyze_suspicious_event(
    event: SuspiciousEvent,
    context: RetrievedContext,
    risk: Optional[RiskAssessment] = None,
) -> ContextualAnalysis:
    """
    Phase 1 stub returning a rule-based ContextualAnalysis matching the Module 5 contract.
    Real Groq LLM + fallback logic will be implemented in Phase 4.
    """
    facts = [
        f"event_id={event.event_id}",
        f"cloud_provider={event.cloud_provider}",
        f"event_type={event.event_type}",
        f"user_id={event.user_id}",
        f"resource={event.resource}",
        f"location_status={event.location_status}",
    ]
    if event.event_name:
        facts.append(f"event_name={event.event_name}")

    return ContextualAnalysis(
        incident_summary=f"[Stub] {event.threat_type} flagged for {event.user_id} on {event.resource}.",
        possible_attack_type=event.threat_type,
        explanation="; ".join(event.reason) if event.reason else "Flagged by Module 3 detector.",
        facts_from_event=facts,
        source_claims=[],
        hypotheses=[],
        potential_impact="Pending Phase 4 contextual analysis.",
        investigation_steps=["Review raw cloud audit event and actor identity."],
        suggested_next_steps=["Await Module 5 LLM integration or review Module 6 recommendations."],
        limitations=["Stubbed Phase 1 analysis; no RAG chunks or LLM inference executed."],
        confidence_notes=[f"Module 3 confidence: {event.confidence:.2f}"],
        source_references=[c.source_ref for c in context.chunks],
    )
