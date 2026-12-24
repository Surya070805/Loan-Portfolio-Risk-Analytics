import json
import os
import pickle
import streamlit as st

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RAG_DIR = os.path.join(BASE_DIR, "lendingclub_credit_rag")

# ---------------------------------------------------------
# SHARED EXTERNAL PLATFORM LINKS
# ---------------------------------------------------------
PLATFORM_LINKS = {
    "crm": "https://loan-portfolio-risk-analytics.vercel.app",
    "health": "https://loan-portfolio-risk-analytics.vercel.app/health",
    "ml_api": "https://23f2003050-lendingclub-ml-api.hf.space",
    "github": "https://github.com/Surya070805/Loan-Portfolio-Risk-Analytics",
}

# ---------------------------------------------------------
# BORROWER PRESETS & FORM OPTIONS
# ---------------------------------------------------------
BORROWER_PRESETS = {
    "Custom": None,
    "Prime borrower": {
        "annual_inc": 125000,
        "emp_length": "10+ years",
        "home_ownership": "MORTGAGE",
        "verification_status": "Source Verified",
        "addr_state": "CA",
        "fico_score": 780,
        "dti": 11.5,
        "revol_bal": 6500,
        "revol_util": 14.0,
        "delinq_2yrs": 0,
        "total_acc": 28,
        "loan_amnt": 12000,
        "term": " 36 months",
        "purpose": "credit_card",
    },
    "Borderline / review": {
        "annual_inc": 62000,
        "emp_length": "3 years",
        "home_ownership": "RENT",
        "verification_status": "Verified",
        "addr_state": "TX",
        "fico_score": 655,
        "dti": 29.0,
        "revol_bal": 19500,
        "revol_util": 64.0,
        "delinq_2yrs": 1,
        "total_acc": 16,
        "loan_amnt": 18000,
        "term": " 60 months",
        "purpose": "debt_consolidation",
    },
    "High risk / decline": {
        "annual_inc": 38000,
        "emp_length": "< 1 year",
        "home_ownership": "RENT",
        "verification_status": "Not Verified",
        "addr_state": "FL",
        "fico_score": 595,
        "dti": 42.5,
        "revol_bal": 28000,
        "revol_util": 92.0,
        "delinq_2yrs": 3,
        "total_acc": 9,
        "loan_amnt": 24000,
        "term": " 60 months",
        "purpose": "small_business",
    },
}

DEFAULT_PROFILE = {
    "annual_inc": 75000,
    "emp_length": "5 years",
    "home_ownership": "RENT",
    "verification_status": "Source Verified",
    "addr_state": "CA",
    "fico_score": 710,
    "dti": 16.5,
    "revol_bal": 12500,
    "revol_util": 35.0,
    "delinq_2yrs": 0,
    "total_acc": 22,
    "loan_amnt": 15000,
    "term": " 36 months",
    "purpose": "debt_consolidation",
}

EMP_OPTIONS = ["< 1 year", "1 year", "2 years", "3 years", "5 years", "10+ years"]
HOME_OPTIONS = ["MORTGAGE", "RENT", "OWN"]
VERIF_OPTIONS = ["Source Verified", "Verified", "Not Verified"]
STATE_OPTIONS = ["CA", "NY", "TX", "FL", "IL", "PA", "OH", "WA", "NC", "VA"]
TERM_OPTIONS = [" 36 months", " 60 months"]
PURPOSE_OPTIONS = [
    "debt_consolidation",
    "credit_card",
    "home_improvement",
    "major_purchase",
    "small_business",
    "medical",
    "car",
]

# ---------------------------------------------------------
# LAZY CACHED LOADERS (ZERO HEAVY IMPORTS UNTIL NEEDED)
# ---------------------------------------------------------
@st.cache_data
def load_portfolio_stats() -> dict:
    """Loads pre-aggregated 2.26M-loan stats instantly (<1 ms, zero PyTorch/ChromaDB)."""
    stats_path = os.path.join(RAG_DIR, "portfolio_stats.json")
    if os.path.exists(stats_path):
        with open(stats_path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "total_rows": 2260668,
        "total_funded": 34.0e9,
        "avg_rate": 13.09,
        "avg_fico": 700.6,
        "matured_default_rate": 0.1996,
    }


@st.cache_resource
def load_llm_pipeline():
    """Imported lazily so Portfolio Overview & Underwriting stay instant."""
    from lendingclub_credit_rag.llm_pipeline import CreditPolicyLLMPipeline

    return CreditPolicyLLMPipeline()


@st.cache_resource
def load_models():
    art_dir = os.path.join(RAG_DIR, "model_artifacts")
    with open(os.path.join(art_dir, "preprocessor.pkl"), "rb") as f:
        preprocessor = pickle.load(f)
    with open(os.path.join(art_dir, "xgb_credit_model.pkl"), "rb") as f:
        xgb_model = pickle.load(f)
    with open(os.path.join(art_dir, "scorecard_model.pkl"), "rb") as f:
        scorecard = pickle.load(f)
    return preprocessor, xgb_model, scorecard


def classify_underwriting(pd_prob: float, fico_score: float, dti: float):
    """Maps predicted PD, FICO, and DTI into Basel risk grade and decision tier."""
    if pd_prob < 0.12 and fico_score >= 680 and dti <= 25:
        return "Grade A", "APPROVED — Prime auto-approval", "green", ":material/check_circle:"
    if pd_prob < 0.18 and fico_score >= 640 and dti <= 35:
        return "Grade B", "APPROVED — Standard underwrite", "green", ":material/check_circle:"
    if pd_prob < 0.24 and fico_score >= 620 and dti <= 40:
        return "Grade C", "APPROVED — Risk-priced premium", "orange", ":material/info:"
    if pd_prob < 0.32:
        return "Grade D / E", "MANUAL REVIEW — Strict verification", "orange", ":material/pending:"
    return "Grade F / G", "DECLINED — Adverse action required", "red", ":material/cancel:"
