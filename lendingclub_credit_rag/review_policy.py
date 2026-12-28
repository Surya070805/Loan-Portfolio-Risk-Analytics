"""Shared underwriting thresholds for live scoring and retrospective replay."""

POLICY_VERSION = "underwriting-v1"
APPROVAL_TIERS = (
    (0.12, 680, 25, "Grade A", "APPROVED (Prime Auto-Approval)"),
    (0.18, 640, 35, "Grade B", "APPROVED (Standard Underwrite)"),
    (0.24, 620, 40, "Grade C", "APPROVED (Higher Risk Premium)"),
)
DECLINE_THRESHOLD = 0.32


def classify_decision(pd_prob, fico_score, dti):
    for cutoff, fico_min, dti_max, grade, decision in APPROVAL_TIERS:
        if pd_prob < cutoff and fico_score >= fico_min and dti <= dti_max:
            return grade, decision
    if pd_prob < DECLINE_THRESHOLD:
        return "Grade D / E", "MANUAL REVIEW (Strict Verification Required)"
    return "Grade F / G", "DECLINED (Adverse Action Notice Required)"


def decision_stage(decision):
    return decision.split(" (", 1)[0].replace(" ", "_")
