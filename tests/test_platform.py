"""Automated verification suite for Underwriting ML artifacts and Hybrid Regulatory RAG."""
import os
import sys
import pickle
import pandas as pd

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from lendingclub_credit_rag.evaluate_rag import run_evaluation


def test_underwriting_ml_inference():
    art_dir = os.path.join(ROOT_DIR, "lendingclub_credit_rag", "model_artifacts")
    with open(os.path.join(art_dir, "preprocessor.pkl"), "rb") as f:
        preprocessor = pickle.load(f)
    with open(os.path.join(art_dir, "xgb_credit_model.pkl"), "rb") as f:
        xgb_model = pickle.load(f)

    sample = pd.DataFrame([
        {
            "loan_amnt": 15000,
            "term": " 36 months",
            "emp_length": "5 years",
            "home_ownership": "MORTGAGE",
            "annual_inc": 85000,
            "verification_status": "Source Verified",
            "purpose": "debt_consolidation",
            "addr_state": "CA",
            "dti": 14.5,
            "delinq_2yrs": 0,
            "fico_score": 730,
            "revol_bal": 10500,
            "revol_util": 28.0,
            "total_acc": 18,
        },
        {
            "loan_amnt": 32000,
            "term": " 60 months",
            "emp_length": "< 1 year",
            "home_ownership": "RENT",
            "annual_inc": 36000,
            "verification_status": "Not Verified",
            "purpose": "small_business",
            "addr_state": "NV",
            "dti": 36.0,
            "delinq_2yrs": 2,
            "fico_score": 615,
            "revol_bal": 24000,
            "revol_util": 88.0,
            "total_acc": 9,
        },
    ])

    X_proc = preprocessor.transform(sample)
    probs = xgb_model.predict_proba(X_proc)[:, 1]
    assert len(probs) == 2
    assert probs[0] < 0.15, f"Expected prime borrower PD < 15%, got {probs[0]:.2%}"
    assert probs[1] > 0.30, f"Expected high-risk borrower PD > 30%, got {probs[1]:.2%}"
    assert probs[0] < probs[1]
    print(f"ML Inference Check PASSED -> Prime PD={probs[0]:.2%}, High-Risk PD={probs[1]:.2%}")


def test_rag_pipeline():
    run_evaluation()


if __name__ == "__main__":
    test_underwriting_ml_inference()
    test_rag_pipeline()
    print("\nALL PLATFORM TESTS PASSED!")
