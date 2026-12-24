import time
import pandas as pd
import streamlit as st
from lendingclub_credit_rag import telemetry
from ui_core import (
    BORROWER_PRESETS,
    DEFAULT_PROFILE,
    EMP_OPTIONS,
    HOME_OPTIONS,
    PURPOSE_OPTIONS,
    STATE_OPTIONS,
    TERM_OPTIONS,
    VERIF_OPTIONS,
    classify_underwriting,
    load_models,
)

try:
    preprocessor, xgb_model, _ = load_models()
    models_ready, model_err = True, None
except Exception as exc:
    preprocessor, xgb_model = None, None
    models_ready, model_err = False, str(exc)

st.caption(
    "Scores Probability of Default (PD) strictly using **application-time features** "
    "(zero post-origination leakage). Select a preset profile or customize inputs below."
)

if not models_ready:
    st.error(f"Model artifacts unavailable: {model_err}", icon=":material/error:")
    st.stop()

preset_choice = st.segmented_control(
    "Quick demo profiles",
    list(BORROWER_PRESETS.keys()),
    default="Prime borrower",
)
active_profile = BORROWER_PRESETS.get(preset_choice) or DEFAULT_PROFILE

with st.form("underwriting_form"):
    col_u1, col_u2, col_u3 = st.columns(3)

    with col_u1:
        st.markdown("##### :material/person: Applicant profile")
        annual_inc = st.number_input(
            "Annual income ($)",
            min_value=10000,
            max_value=1000000,
            value=int(active_profile["annual_inc"]),
            step=5000,
        )
        emp_length = st.selectbox(
            "Employment length",
            EMP_OPTIONS,
            index=EMP_OPTIONS.index(active_profile["emp_length"]),
        )
        home_ownership = st.selectbox(
            "Home ownership",
            HOME_OPTIONS,
            index=HOME_OPTIONS.index(active_profile["home_ownership"]),
        )
        verification_status = st.selectbox(
            "Income verification",
            VERIF_OPTIONS,
            index=VERIF_OPTIONS.index(active_profile["verification_status"]),
        )
        addr_state = st.selectbox(
            "Applicant state",
            STATE_OPTIONS,
            index=STATE_OPTIONS.index(active_profile["addr_state"]),
        )

    with col_u2:
        st.markdown("##### :material/credit_score: Credit bureau file")
        fico_score = st.slider(
            "FICO credit score",
            min_value=580,
            max_value=850,
            value=int(active_profile["fico_score"]),
            step=5,
        )
        dti = st.slider(
            "Debt-to-income ratio (DTI %)",
            min_value=0.0,
            max_value=60.0,
            value=float(active_profile["dti"]),
            step=0.5,
        )
        revol_bal = st.number_input(
            "Revolving balance ($)",
            min_value=0,
            max_value=200000,
            value=int(active_profile["revol_bal"]),
            step=1000,
        )
        revol_util = st.slider(
            "Revolving utilization (%)",
            min_value=0.0,
            max_value=120.0,
            value=float(active_profile["revol_util"]),
            step=1.0,
        )
        delinq_2yrs = st.number_input(
            "Delinquencies (past 2 years)",
            min_value=0,
            max_value=10,
            value=int(active_profile["delinq_2yrs"]),
            step=1,
        )
        total_acc = st.number_input(
            "Total credit accounts",
            min_value=1,
            max_value=80,
            value=int(active_profile["total_acc"]),
            step=1,
        )

    with col_u3:
        st.markdown("##### :material/request_quote: Loan request")
        loan_amnt = st.number_input(
            "Requested loan amount ($)",
            min_value=1000,
            max_value=40000,
            value=int(active_profile["loan_amnt"]),
            step=1000,
        )
        term = st.selectbox(
            "Loan term",
            TERM_OPTIONS,
            index=TERM_OPTIONS.index(active_profile["term"]),
        )
        purpose = st.selectbox(
            "Loan purpose",
            PURPOSE_OPTIONS,
            index=PURPOSE_OPTIONS.index(active_profile["purpose"]),
        )
        st.space("medium")
        lti_preview = loan_amnt / annual_inc if annual_inc else 0.0
        st.metric("Loan-to-income ratio", f"{lti_preview:.1%}", border=True)
        submit_btn = st.form_submit_button(
            "Run credit decisioning",
            icon=":material/bolt:",
            type="primary",
            width="stretch",
        )

if submit_btn:
    input_data = pd.DataFrame([{
        "loan_amnt": loan_amnt,
        "term": term,
        "emp_length": emp_length,
        "home_ownership": home_ownership,
        "annual_inc": annual_inc,
        "verification_status": verification_status,
        "purpose": purpose,
        "addr_state": addr_state,
        "dti": dti,
        "delinq_2yrs": delinq_2yrs,
        "fico_score": fico_score,
        "revol_bal": revol_bal,
        "revol_util": revol_util,
        "total_acc": total_acc,
    }])

    t_start = time.perf_counter()
    X_trans = preprocessor.transform(input_data)
    pd_prob = float(xgb_model.predict_proba(X_trans)[0, 1])
    ml_latency_ms = (time.perf_counter() - t_start) * 1000.0

    grade, decision, badge_color, badge_icon = classify_underwriting(pd_prob, fico_score, dti)

    risk_factors = []
    if dti > 30:
        risk_factors.append(f"High debt-to-income ratio ({dti:.1f}% exceeds optimal 25% benchmark)")
    if fico_score < 660:
        risk_factors.append(f"Sub-prime FICO score ({fico_score} is below 680 prime threshold)")
    if revol_util > 60:
        risk_factors.append(f"Elevated revolving credit utilization ({revol_util:.0f}% line exhaustion)")
    if delinq_2yrs > 0:
        risk_factors.append(f"Recent derogatory history ({delinq_2yrs} delinquencies in past 24 months)")
    if loan_amnt > annual_inc * 0.35:
        risk_factors.append(f"High loan-to-income exposure ({loan_amnt / annual_inc:.1%} of gross income)")

    st.session_state["applicant_input"] = input_data.iloc[0].to_dict()
    st.session_state["predicted_pd"] = pd_prob
    st.session_state["decision"] = decision
    st.session_state["grade"] = grade
    st.session_state["adverse_reasons"] = risk_factors
    st.session_state["ml_latency_ms"] = ml_latency_ms

    telemetry.log_event(
        module="underwriting_ml",
        endpoint="streamlit_underwriting",
        status="success",
        provider="xgboost",
        query_summary=f"FICO={fico_score}, DTI={dti}, Inc={annual_inc}, Amt={loan_amnt}, State={addr_state}",
        total_ms=ml_latency_ms,
        predicted_pd=pd_prob,
        decision=decision,
    )

# Show latest decision (persisted across reruns)
if "predicted_pd" in st.session_state:
    pd_prob = st.session_state["predicted_pd"]
    grade = st.session_state["grade"]
    decision = st.session_state["decision"]
    risk_factors = st.session_state.get("adverse_reasons", [])
    ml_latency_ms = st.session_state.get("ml_latency_ms", 0.0)
    app_in = st.session_state.get("applicant_input", {})
    _, _, badge_color, badge_icon = classify_underwriting(
        pd_prob, app_in.get("fico_score", 700), app_in.get("dti", 15)
    )

    st.subheader("Decision summary", icon=":material/fact_check:", anchor=False)
    r1, r2, r3 = st.columns(3, border=True)
    with r1:
        st.metric("Probability of default (PD)", f"{pd_prob:.1%}", f"{ml_latency_ms:.1f} ms inference")
    with r2:
        st.metric("Basel risk grade", grade)
    with r3:
        st.caption("Underwriting status")
        st.badge(decision, icon=badge_icon, color=badge_color)

    st.progress(min(max(pd_prob, 0.0), 1.0), text=f"Relative default risk gauge: {pd_prob:.1%} PD")

    with st.container(border=True):
        st.markdown("**Key underwriting drivers**")
        if not risk_factors:
            st.success(
                "Clean applicant profile — low debt burden, strong FICO score, and healthy credit utilization.",
                icon=":material/check_circle:",
            )
        else:
            for rf in risk_factors:
                st.warning(rf, icon=":material/warning:")
            st.space("small")
            st.page_link(
                "app_pages/denial_notices.py",
                label="Draft pre-filled CFPB Reg B denial notice (ECOA)",
                icon=":material/description:",
            )
