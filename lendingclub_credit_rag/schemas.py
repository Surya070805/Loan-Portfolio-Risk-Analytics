from typing import List, Optional
from pydantic import BaseModel, Field

class PolicyCitation(BaseModel):
    document_title: str = Field(description="Title of the source filing, e.g. '2017 Form 10-K'")
    effective_date: str = Field(description="Filing or effective date, e.g. '2017-12-31'")
    applicable_period: str = Field(description="Historical period, e.g. 'Public Hypergrowth (2013-2017)'")
    policy_topic: str = Field(description="Primary policy topic, e.g. 'Credit Eligibility & Underwriting'")
    excerpt: str = Field(description="Exact excerpt cited from the regulatory filing")
    source_url: Optional[str] = Field(default=None, description="URL to the SEC EDGAR filing")

class UnderwritingRule(BaseModel):
    rule_name: str = Field(description="Name of the credit rule, e.g. 'Minimum FICO Cutoff'")
    threshold_value: str = Field(description="Documented policy threshold, e.g. '660'")
    verification_requirement: str = Field(description="Stated income vs W-2/4506-T verification requirements")
    regulatory_basis: str = Field(description="Underwriting policy basis or regulation (e.g., 'CFPB Reg B § 1002.9')")

class GroundingReport(BaseModel):
    """Deterministic citation grounding and hallucination audit for a RAG answer."""
    grounding_score: float = Field(ge=0.0, le=1.0, description="Weighted grounding ratio across titles, excerpts, and numeric overlap")
    hallucination_flag: bool = Field(description="True when grounding_score < 0.60 or citations are missing/unmatched")
    title_match_rate: float = Field(ge=0.0, le=1.0)
    excerpt_match_rate: float = Field(ge=0.0, le=1.0)
    evidence_overlap_rate: float = Field(ge=0.0, le=1.0)
    ungrounded_items: List[str] = Field(default_factory=list, description="Specific citations or numbers not traced to retrieved context")


class CreditPolicyAnalysis(BaseModel):
    """Pydantic model for structured, regulatory-grade RAG answers."""
    query: str = Field(description="The original credit risk or policy question")
    executive_summary: str = Field(description="Comprehensive executive policy answer grounded in retrieved filings")
    underwriting_rules: List[UnderwritingRule] = Field(description="Specific documented underwriting criteria and knockouts")
    historical_evolution: str = Field(description="Analysis of how this policy evolved across 2009-2025 eras")
    lakehouse_cross_verification: str = Field(description="Comparison between documented policy and empirical 2.26M loan Lakehouse findings")
    citations: List[PolicyCitation] = Field(description="Auditable legal citations from SEC EDGAR and CFPB documents")
