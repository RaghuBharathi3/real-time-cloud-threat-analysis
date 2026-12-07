"""
Shared Pydantic data contracts for Modules 1-6 (Phase 2).
"""
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class SuspiciousEvent(BaseModel):
    """Built from Module 3 output plus the raw/normalized event."""
    event_id: str
    timestamp: str
    cloud_provider: str
    event_type: str
    event_name: Optional[str] = None
    user_id: str
    resource: str
    ip_address: str
    location: Optional[str] = "Unknown"
    location_status: Literal["known", "unknown"] = "unknown"
    features: Dict[str, Any] = Field(default_factory=dict)
    threat_type: str
    model_label: str
    confidence: float = Field(..., ge=0.0, le=1.0)
    reason: List[str] = Field(default_factory=list)


class RetrievedChunk(BaseModel):
    """Single knowledge base chunk returned by Module 4."""
    chunk_id: str
    text: str
    title: str
    source_ref: str
    chunk_type: Literal["attack_technique", "investigation", "mitigation"]
    score: float = 0.0


class RetrievedContext(BaseModel):
    """Module 4 retrieval output."""
    query: str
    chunks: List[RetrievedChunk] = Field(default_factory=list)


class SourceClaim(BaseModel):
    """A claim grounded in a specific retrieved knowledge base chunk."""
    claim: str
    chunk_id: str


class ContextualAnalysis(BaseModel):
    """Module 5 validated LLM/fallback contextual analysis."""
    incident_summary: str
    possible_attack_type: str
    explanation: str
    facts_from_event: List[str] = Field(default_factory=list)
    source_claims: List[SourceClaim] = Field(default_factory=list)
    hypotheses: List[str] = Field(default_factory=list)
    potential_impact: str
    investigation_steps: List[str] = Field(default_factory=list)
    suggested_next_steps: List[str] = Field(default_factory=list)
    limitations: List[str] = Field(default_factory=list)
    confidence_notes: List[str] = Field(default_factory=list)
    source_references: List[str] = Field(default_factory=list)


class RecommendationItem(BaseModel):
    """Deterministic recommendation with stable rule-table ID."""
    id: str
    action: str
    requires_approval: bool = True


class RiskAssessment(BaseModel):
    """Module 6 deterministic risk scoring and recommendations output."""
    risk_score: int = Field(..., ge=0, le=100)
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    score_breakdown: Dict[str, int] = Field(default_factory=dict)
    recommendations: List[RecommendationItem] = Field(default_factory=list)


class AnalystDecision(BaseModel):
    """Analyst approval/rejection record (never executes cloud actions)."""
    decision_id: str
    alert_id: str
    recommendation_id: str
    decision: Literal["approved", "rejected"]
    reason: str = Field(..., min_length=1)
    analyst_id: str
    timestamp: str
