import os
import pickle
import time
import pandas as pd
import streamlit as st
from lendingclub_credit_rag import telemetry
from lendingclub_credit_rag.llm_pipeline import CreditPolicyLLMPipeline

# Configure page
st.set_page_config(
    page_title="LendingClub Credit Intelligence Platform",
    page_icon=":material/account_balance:",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------------------------------------------------------
# PRESET BORROWER PROFILES (FOR QUICK DEMO TESTING)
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
# CACHED LOADERS FOR MODELS & RAG PIPELINE
# ---------------------------------------------------------
@st.cache_resource
def load_llm_pipeline():
    return CreditPolicyLLMPipeline()


@st.cache_resource
def load_models():
    art_dir = os.path.join(os.path.dirname(__file__), "lendingclub_credit_rag", "model_artifacts")
    with open(os.path.join(art_dir, "preprocessor.pkl"), "rb") as f:
        preprocessor = pickle.load(f)
    with open(os.path.join(art_dir, "xgb_credit_model.pkl"), "rb") as f:
        xgb_model = pickle.load(f)
    with open(os.path.join(art_dir, "scorecard_model.pkl"), "rb") as f:
        scorecard = pickle.load(f)
    return preprocessor, xgb_model, scorecard


llm_pipeline = load_llm_pipeline()

try:
    preprocessor, xgb_model, scorecard = load_models()
    models_ready = True
except Exception as e:
    st.error(f"Error loading model artifacts: {e}", icon=":material/error:")
    models_ready = False

# ---------------------------------------------------------
# SIDEBAR CONFIGURATION
# ---------------------------------------------------------
with st.sidebar:
    st.markdown("#### :material/hub: System architecture")
    st.badge("Hybrid RAG ready", icon=":material/check_circle:", color="green")
    st.caption(
        "ChromaDB (384-d `all-MiniLM-L6-v2`) + BM25 Reciprocal Rank Fusion "
        "over 2,100 SEC & CFPB policy chunks."
    )
    if models_ready:
        st.badge("XGBoost PD model loaded", icon=":material/model_training:", color="blue")
    else:
        st.badge("ML artifacts unavailable", icon=":material/warning:", color="orange")

    st.space("small")
    st.markdown("#### :material/key: LLM provider")
    llm_provider = st.selectbox(
        "Synthesis engine",
        [
            "Offline local synthesis (No key required)",
            "Google Gemini",
            "OpenAI",
        ],
    )

    user_api_key = ""
    if llm_provider == "Google Gemini":
        user_api_key = st.text_input(
            "Gemini API key",
            type="password",
            placeholder="Paste AI Studio API key",
        )
        st.caption("Free keys available at [aistudio.google.com](https://aistudio.google.com).")
        if not user_api_key.strip():
            st.caption("No key entered — will run in offline local mode.")
    elif llm_provider == "OpenAI":
        user_api_key = st.text_input(
            "OpenAI API key",
            type="password",
            placeholder="sk-...",
        )
        if not user_api_key.strip():
            st.caption("No key entered — will run in offline local mode.")
    else:
        st.caption("Uses reconciled Lakehouse stats + Hybrid RAG extraction with zero API cost.")

    st.space("small")
    st.markdown("#### :material/verified_user: Data contracts")
    st.caption("All policy syntheses are strictly validated against `CreditPolicyAnalysis` Pydantic schemas.")

# ---------------------------------------------------------
# HEADER
# ---------------------------------------------------------
lh_stats = llm_pipeline.lh_stats
lh_total_loans = lh_stats.get("total_rows", 2260668)
lh_funded_bn = lh_stats.get("total_funded", 34.0e9) / 1e9
lh_avg_rate = lh_stats.get("avg_rate", 13.09)
lh_avg_fico = lh_stats.get("avg_fico", 700.6)
lh_matured_def = lh_stats.get("matured_default_rate", 0.1996)

st.title("LendingClub credit intelligence", anchor=False)
st.caption(
    f"End-to-end medallion lakehouse ({lh_total_loans:,} loans)  •  "
    "Leakage-free default risk ML  •  Hybrid SEC/CFPB policy RAG  •  "
    "CFPB Reg B adverse action generator"
)

with st.container(horizontal=True):
    st.link_button(
        "Open Node.js + PostgreSQL CRM",
        "https://loan-portfolio-risk-analytics.vercel.app",
        icon=":material/rocket_launch:",
        type="primary",
    )
    st.link_button(
        "Live system health",
        "https://loan-portfolio-risk-analytics.vercel.app/health",
        icon=":material/monitor_heart:",
    )
    st.link_button(
        "ML & RAG API (HF Spaces)",
        "https://23f2003050-lendingclub-ml-api.hf.space",
        icon=":material/api:",
    )
    st.link_button(
        "GitHub repo",
        "https://github.com/Surya070805/Loan-Portfolio-Risk-Analytics",
        icon=":material/code:",
    )

# ---------------------------------------------------------
# TABS
# ---------------------------------------------------------
tab1, tab2, tab3, tab4, tab5 = st.tabs([
    ":material/analytics: Portfolio & architecture",
    ":material/speed: Underwriting simulator",
    ":material/menu_book: Policy & regulatory RAG",
    ":material/description: ECOA adverse action",
    ":material/monitoring: Observability & logs",
])

# =========================================================
# TAB 1: PORTFOLIO & ARCHITECTURE
# =========================================================
with tab1:
    with st.container(horizontal=True):
        st.metric(
            "Reconciled funded loans",
            f"{lh_total_loans:,}",
            "2007–2018 full SEC history",
            border=True,
        )
        st.metric(
            "Funded loan volume",
            f"${lh_funded_bn:.2f}B",
            "Vintage $6.66B + Modern $27.34B",
            border=True,
        )
        st.metric(
            "Avg interest rate",
            f"{lh_avg_rate:.2f}%",
            f"Avg FICO {lh_avg_fico:.0f}",
            border=True,
        )
        st.metric(
            "Matured default rate",
            f"{lh_matured_def:.2%}",
            "Fully paid vs. charged off",
            border=True,
        )

    # Interactive portfolio charts from reconciled stats
    grade_counts = lh_stats.get("grade_counts", {})
    grade_rates = lh_stats.get("grade_rates", {})
    grade_matured_defaults = lh_stats.get("grade_matured_defaults", {})

    if grade_counts and grade_rates:
        grades = sorted(grade_counts.keys())
        grade_df = pd.DataFrame({
            "Grade": grades,
            "Loans": [grade_counts.get(g, 0) for g in grades],
            "Avg interest rate (%)": [round(grade_rates.get(g, 0), 2) for g in grades],
            "Matured default rate (%)": [round(grade_matured_defaults.get(g, 0) * 100, 2) for g in grades],
        })

        chart_col1, chart_col2 = st.columns(2)
        with chart_col1:
            with st.container(border=True):
                st.markdown("**Loan volume by credit grade (A–G)**")
                st.caption("Total funded loans reconciled across the complete 2007–2018 dataset.")
                st.bar_chart(grade_df, x="Grade", y="Loans", height=260)

        with chart_col2:
            with st.container(border=True):
                st.markdown("**Risk-based pricing vs. matured default rate (%)**")
                st.caption("Portfolio interest rate tracks actual matured default progression from Grade A to G.")
                st.bar_chart(
                    grade_df,
                    x="Grade",
                    y=["Avg interest rate (%)", "Matured default rate (%)"],
                    stack=False,
                    height=260,
                )

    st.subheader("Medallion lakehouse pipeline", icon=":material/layers:", anchor=False)
    p1, p2, p3, p4 = st.columns(4, border=True)
    with p1:
        st.markdown("**:material/cloud_upload: 1. Bronze**")
        st.badge("MinIO S3", color="gray")
        st.caption("Raw multi-GB CSV & gzip archives: 2.26M funded, 27.65M rejected, 2.93M status records.")
    with p2:
        st.markdown("**:material/cleaning_services: 2. Silver**")
        st.badge("DuckDB SIMD", color="blue")
        st.caption("Out-of-core streaming cleanse, DTI normalization, knockout filters, and target extraction.")
    with p3:
        st.markdown("**:material/table_chart: 3. Gold**")
        st.badge("ZSTD Parquet", color="green")
        st.caption("Star schema (`vw_loans` + 4 dimension tables) compressed for Power BI & Fabric Direct Lake.")
    with p4:
        st.markdown("**:material/neurology: 4. AI serving**")
        st.badge("XGBoost + RAG", color="orange")
        st.caption("Application-time PD scoring, ChromaDB + BM25 RRF policy search, and Reg B notices.")

    with st.container(border=True):
        st.markdown("**Engineering trade-offs & storage benchmarks**")
        st.dataframe(
            pd.DataFrame({
                "Layer / metric": [
                    "Raw CSV storage",
                    "Gold Parquet footprint",
                    "Compression ratio",
                    "Scan query latency",
                    "BI semantic model mode",
                ],
                "Traditional Pandas / cloud warehouse": [
                    "1.8 GB uncompressed",
                    "1.8 GB in RAM (OOM risk)",
                    "0%",
                    "42.5 s (cold cloud scan)",
                    "Import mode (5–10 min sync)",
                ],
                "Implemented stack (DuckDB + MinIO + Fabric)": [
                    "1.8 GB MinIO S3 object store",
                    "41.8 MB Snappy/ZSTD Parquet",
                    "~85%+ reduction",
                    "0.85 s (DuckDB vectorized SIMD)",
                    "Direct Lake (instant refresh)",
                ],
            }),
            hide_index=True,
            width="stretch",
        )
        st.caption("DuckDB runs vectorized SQL directly over Parquet on commodity hardware with zero cloud compute cost.")

# =========================================================
# TAB 2: UNDERWRITING & DEFAULT RISK SIMULATOR
# =========================================================
with tab2:
    st.subheader("Real-time loan underwriting simulator", icon=":material/speed:", anchor=False)
    st.caption(
        "Predicts Probability of Default (PD) and Basel risk grade strictly from application-time "
        "features with zero post-origination leakage. Pick a preset or customize below."
    )

    preset_choice = st.segmented_control(
        "Quick demo profiles",
        list(BORROWER_PRESETS.keys()),
        default="Custom",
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
            st.caption(f"Loan-to-income ratio: **{lti_preview:.1%}**")
            submit_btn = st.form_submit_button(
                "Run underwriting engine",
                icon=":material/bolt:",
                type="primary",
                width="stretch",
            )

    if submit_btn and models_ready:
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

        t_ml_start = time.perf_counter()
        X_trans = preprocessor.transform(input_data)
        pd_prob = float(xgb_model.predict_proba(X_trans)[0, 1])
        ml_latency_ms = (time.perf_counter() - t_ml_start) * 1000.0

        st.session_state["applicant_input"] = input_data.iloc[0].to_dict()
        st.session_state["predicted_pd"] = pd_prob

        if pd_prob < 0.12 and fico_score >= 680 and dti <= 25:
            grade = "Grade A"
            decision = "APPROVED (Prime auto-approval)"
            badge_color = "green"
            badge_icon = ":material/check_circle:"
        elif pd_prob < 0.18 and fico_score >= 640 and dti <= 35:
            grade = "Grade B"
            decision = "APPROVED (Standard underwrite)"
            badge_color = "green"
            badge_icon = ":material/check_circle:"
        elif pd_prob < 0.24 and fico_score >= 620 and dti <= 40:
            grade = "Grade C"
            decision = "APPROVED (Higher risk premium)"
            badge_color = "orange"
            badge_icon = ":material/info:"
        elif pd_prob < 0.32:
            grade = "Grade D / E"
            decision = "MANUAL REVIEW (Strict verification)"
            badge_color = "orange"
            badge_icon = ":material/pending:"
        else:
            grade = "Grade F / G"
            decision = "DECLINED (Adverse action required)"
            badge_color = "red"
            badge_icon = ":material/cancel:"

        st.session_state["decision"] = decision
        st.session_state["grade"] = grade

        telemetry.log_event(
            module="underwriting_ml",
            endpoint="streamlit_tab2",
            status="success",
            provider="xgboost",
            query_summary=f"FICO={fico_score}, DTI={dti}, Inc={annual_inc}, Amt={loan_amnt}, State={addr_state}",
            total_ms=ml_latency_ms,
            predicted_pd=pd_prob,
            decision=decision,
        )

        st.markdown("#### Underwriting decision summary")
        res1, res2, res3 = st.columns(3, border=True)
        with res1:
            st.metric("Probability of default (PD)", f"{pd_prob:.1%}", f"{ml_latency_ms:.1f} ms inference")
        with res2:
            st.metric("Basel risk grade", grade)
        with res3:
            st.caption("Underwriting status")
            st.badge(decision, icon=badge_icon, color=badge_color)

        st.progress(min(max(pd_prob, 0.0), 1.0), text=f"Relative default risk gauge: {pd_prob:.1%} PD")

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

        st.session_state["adverse_reasons"] = risk_factors

        with st.container(border=True):
            st.markdown("**Key risk drivers**")
            if not risk_factors:
                st.success(
                    "Clean applicant profile — low debt burden, strong FICO score, and healthy utilization.",
                    icon=":material/check_circle:",
                )
            else:
                for rf in risk_factors:
                    st.warning(rf, icon=":material/warning:")
                st.caption(
                    "Open the **ECOA adverse action** tab to preview and download a pre-filled "
                    "CFPB Model Form C-1 notice for this applicant."
                )

# =========================================================
# TAB 3: CREDIT POLICY & REGULATORY RAG
# =========================================================
with tab3:
    st.subheader("Credit policy & regulatory RAG assistant", icon=":material/menu_book:", anchor=False)
    st.caption(
        "Hybrid dense + BM25 RRF retrieval over 2,100 metadata-enriched chunks from "
        "2009–2025 SEC filings (Prospectus, 10-K, Credit Policy, CFPB Reg B)."
    )

    sample_queries = [
        "Minimum FICO score and knockout underwriting criteria",
        "Maximum DTI ratio threshold and debt limits",
        "Policy on bankruptcies, charge-offs, and collections",
        "Underwriting policy changes after 2016 governance review",
        "Regulation B adverse action notification rules",
    ]

    with st.container(border=True):
        col_r1, col_r2 = st.columns([1, 2])
        with col_r1:
            selected_period = st.selectbox(
                "Policy era filter",
                [
                    "All Periods",
                    "Historical P2P Era (2007-2012)",
                    "Credit Tightening Era (2016-2017)",
                    "Modern Institutional Era (2018-2020)",
                    "Digital Marketplace Bank Era (Post-Radius Bank Acquisition)",
                    "Universal Regulatory Framework",
                ],
            )
            top_k = st.slider("Cited passages to return", 2, 8, 4)

        with col_r2:
            chosen_sample = st.pills(
                "Suggested questions",
                sample_queries,
                selection_mode="single",
            )
            default_query = chosen_sample or "What was the minimum FICO score required for loan approval?"
            user_query = st.text_input("Credit policy question", value=default_query)
            run_rag = st.button(
                "Search credit policy corpus",
                icon=":material/search:",
                type="primary",
            )

    if run_rag and user_query:
        with st.spinner("Executing hybrid search (ChromaDB + BM25 RRF) and grounding audit..."):
            provider_key = "offline"
            if llm_provider == "Google Gemini" and user_api_key.strip():
                provider_key = "gemini"
            elif llm_provider == "OpenAI" and user_api_key.strip():
                provider_key = "openai"

            try:
                rag_result = llm_pipeline.run_query(
                    user_query,
                    period_filter=selected_period,
                    top_k=top_k,
                    provider=provider_key,
                    api_key=user_api_key.strip(),
                    endpoint="streamlit_tab3",
                )
            except Exception as e:
                st.error(
                    f"LLM generation error: {e}. Falling back to offline local synthesis.",
                    icon=":material/error:",
                )
                rag_result = llm_pipeline.run_query(
                    user_query,
                    period_filter=selected_period,
                    top_k=top_k,
                    provider="offline",
                    endpoint="streamlit_tab3_fallback",
                )

        retrieved_chunks = rag_result["chunks"]
        analysis = rag_result["analysis"]
        grounding = rag_result["grounding"]
        metrics = rag_result["metrics"]

        if not retrieved_chunks:
            st.warning(
                "No matching clauses found in ChromaDB. Try broadening your query or period filter.",
                icon=":material/search_off:",
            )
        else:
            with st.container(horizontal=True):
                st.metric("Retrieval latency", f"{metrics['retrieval_ms']:.1f} ms", border=True)
                st.metric("Generation latency", f"{metrics['generation_ms']:.1f} ms", border=True)
                st.metric("Total latency", f"{metrics['total_ms']:.1f} ms", border=True)
                st.metric("Grounding score", f"{grounding.grounding_score:.0%}", border=True)
                with st.container(border=True):
                    st.caption("Hallucination check")
                    if not grounding.hallucination_flag:
                        st.badge("PASS", icon=":material/verified:", color="green")
                    else:
                        st.badge("REVIEW", icon=":material/warning:", color="orange")

            if grounding.ungrounded_items:
                with st.expander("Grounding audit notes", icon=":material/warning:", expanded=False):
                    for note in grounding.ungrounded_items:
                        st.write(f"- {note}")

            with st.container(border=True):
                st.markdown("#### Executive policy synthesis")
                st.badge("Pydantic validated", icon=":material/check:", color="blue")
                st.markdown(analysis.executive_summary)

                st.markdown("##### Documented underwriting guidelines")
                rules_df = pd.DataFrame([{
                    "Rule": r.rule_name,
                    "Threshold / requirement": r.threshold_value,
                    "Verification standard": r.verification_requirement,
                    "Regulatory basis": r.regulatory_basis,
                } for r in analysis.underwriting_rules])
                st.dataframe(rules_df, hide_index=True, width="stretch")

                st.markdown("##### Historical policy evolution (2009–2025)")
                st.markdown(analysis.historical_evolution)

                st.info(
                    f"**Lakehouse portfolio reality check ({lh_total_loans:,} loans):** "
                    f"{analysis.lakehouse_cross_verification}",
                    icon=":material/analytics:",
                )

            st.markdown(f"#### Auditable legal citations ({len(retrieved_chunks)} ranked passages)")
            for idx, chunk in enumerate(retrieved_chunks, 1):
                meta = chunk["metadata"]
                channels = " + ".join(chunk.get("retrieval_channels", ["Dense Vector"]))
                with st.expander(
                    f"Citation #{idx}: {meta.get('document_title', 'SEC Filing')} "
                    f"({meta.get('applicable_period', 'General')}) • "
                    f"RRF {chunk.get('rrf_score', 0):.4f} • "
                    f"Cosine {chunk.get('similarity_score', 0):.2%} [{channels}]",
                    icon=":material/article:",
                    expanded=(idx == 1),
                ):
                    st.caption(
                        f"**Effective:** {meta.get('effective_date', 'N/A')}  •  "
                        f"**Topic:** {meta.get('policy_category', 'Credit Policy')}"
                    )
                    with st.container(border=True):
                        st.markdown(chunk["text"])
                    if meta.get("source_url"):
                        st.markdown(f"Primary filing: [{meta.get('source_url')}]({meta.get('source_url')})")

# =========================================================
# TAB 4: ECOA ADVERSE ACTION NOTICE GENERATOR
# =========================================================
with tab4:
    st.subheader("ECOA adverse action notice generator", icon=":material/description:", anchor=False)
    st.caption(
        "Generates CFPB Model Form C-1 notices (Equal Credit Opportunity Act / Regulation B) "
        "for declined or high-risk applicants."
    )

    applicant = st.session_state.get("applicant_input", {})
    if applicant:
        st.info(
            f"Pre-filled from your latest simulator run (FICO {int(applicant.get('fico_score', 0))}, "
            f"PD {st.session_state.get('predicted_pd', 0):.1%}, {st.session_state.get('decision', '')}).",
            icon=":material/sync:",
        )
    else:
        st.caption("Showing a sample declined applicant. Run the **Underwriting simulator** tab to auto-populate.")

    reasons = st.session_state.get("adverse_reasons") or [
        "Debt-to-income ratio exceeds underwriting threshold (DTI > 35%)",
        "Insufficient credit score for the requested loan amount",
        "Proportion of balances to total credit limits (revolving utilization) is too high",
        "Length of revolving credit history",
    ]

    with st.container(border=True):
        col_a1, col_a2 = st.columns(2)
        with col_a1:
            app_name = st.text_input("Applicant full name", value="Alex J. Taylor")
            app_addr = st.text_input("Applicant address", value="1248 Market Street, San Francisco, CA 94103")
            app_date = st.date_input("Notice date")

        with col_a2:
            cra_name = st.selectbox(
                "Consumer reporting agency (CRA)",
                ["TransUnion LLC", "Experian Information Solutions", "Equifax Information Services"],
            )
            app_fico = st.number_input("Disclosed credit score", value=int(applicant.get("fico_score", 615)))
            app_pd = st.number_input(
                "Estimated probability of default (%)",
                value=float(st.session_state.get("predicted_pd", 0.315) * 100),
                format="%.1f",
            )

        st.markdown("##### Principal reasons for adverse action (max 4 per ECOA)")
        col_r1, col_r2 = st.columns(2)
        with col_r1:
            reason1 = st.text_input("Reason 1", value=reasons[0] if len(reasons) > 0 else "Excessive debt-to-income ratio")
            reason2 = st.text_input("Reason 2", value=reasons[1] if len(reasons) > 1 else "Credit score below minimum underwriting guidelines")
        with col_r2:
            reason3 = st.text_input("Reason 3", value=reasons[2] if len(reasons) > 2 else "Proportion of revolving balance to credit limit too high")
            reason4 = st.text_input("Reason 4", value=reasons[3] if len(reasons) > 3 else "Insufficient unencumbered cash flow")

    adverse_letter = f"""================================================================================
STATEMENT OF CREDIT DENIAL, TERMINATION, OR CHANGE
(Model Form C-1 — Regulation B, 12 C.F.R. Part 1002)
================================================================================

Date: {app_date.strftime('%B %d, %Y')}

Applicant: {app_name}
Address:   {app_addr}

Dear {app_name},

Thank you for your recent application for an unsecured consumer installment loan.
After carefully reviewing your application and credit profile against our established
credit underwriting standards, we regret to inform you that we are unable to approve
your request at this time (estimated PD: {app_pd:.1f}%).

--------------------------------------------------------------------------------
PART I — PRINCIPAL REASON(S) FOR CREDIT DENIAL
--------------------------------------------------------------------------------
Our credit decision was based in whole or in part on the following principal reason(s):

1. {reason1}
2. {reason2}
3. {reason3}
4. {reason4}

--------------------------------------------------------------------------------
PART II — DISCLOSURE OF USE OF INFORMATION OBTAINED FROM AN OUTSIDE SOURCE
--------------------------------------------------------------------------------
Our credit decision was also based in whole or in part on information obtained in a
report from the consumer reporting agency listed below. You have a right under the
Fair Credit Reporting Act to know the information contained in your credit file at the
consumer reporting agency. The reporting agency played no part in our decision and is
unable to supply specific reasons why credit was denied.

Consumer Reporting Agency:
    Name:     {cra_name}
    Address:  P.O. Box 2000, Chester, PA 19016
    Phone:    1-800-916-8800
    Website:  www.transunion.com/credit-disputes

Your Credit Score: {app_fico}
Score Source:      FICO(R) Score 8 based on {cra_name} data
Date of Score:     {app_date.strftime('%B %d, %Y')}
Key Factors Adversely Affecting Score:
  - High revolving balance utilization
  - Debt burden relative to monthly income

--------------------------------------------------------------------------------
EQUAL CREDIT OPPORTUNITY ACT (ECOA) NOTICE
--------------------------------------------------------------------------------
The federal Equal Credit Opportunity Act prohibits creditors from discriminating
against credit applicants on the basis of race, color, religion, national origin,
sex, marital status, age (provided the applicant has the capacity to enter into a
binding contract); because all or part of the applicant's income derives from any
public assistance program; or because the applicant has in good faith exercised any
right under the Consumer Credit Protection Act.

The federal agency that administers compliance with this law concerning this
creditor is the Consumer Financial Protection Bureau, 1700 G Street NW,
Washington, DC 20552.

Sincerely,
Credit Underwriting & Risk Administration
LendingClub Underwriting Services
================================================================================"""

    with st.container(border=True):
        st.markdown("**Generated notice preview**")
        st.code(adverse_letter, language="text")
        st.download_button(
            label="Download adverse action notice (.txt)",
            data=adverse_letter,
            file_name=f"Adverse_Action_Notice_{app_name.replace(' ', '_')}.txt",
            mime="text/plain",
            icon=":material/download:",
            type="primary",
            width="stretch",
        )

# =========================================================
# TAB 5: OBSERVABILITY & AUDIT LOGS
# =========================================================
with tab5:
    st.subheader("Observability, latency & audit logs", icon=":material/monitoring:", anchor=False)
    st.caption(
        "Structured event logs backed by SQLite (`lendingclub_credit_rag/telemetry.db`). "
        "Diagnostic SQL queries live in `sql/diagnostics.sql`."
    )

    summary = telemetry.get_metrics_summary()
    with st.container(horizontal=True):
        st.metric("Total logged events", f"{summary['total_requests']:,}", border=True)
        st.metric("Error rate", f"{summary['error_rate']:.1%}", f"{summary['error_count']} errors", border=True)
        st.metric("Avg latency", f"{summary['avg_total_ms']:.1f} ms", border=True)
        st.metric(
            "Avg grounding score",
            f"{summary['avg_grounding_score']:.0%}" if summary["avg_grounding_score"] is not None else "N/A",
            border=True,
        )
        st.metric(
            "Hallucination rate",
            f"{summary['hallucination_rate']:.1%}",
            f"{summary['hallucination_count']} flagged",
            border=True,
        )

    col_f1, col_f2 = st.columns(2)
    with col_f1:
        status_choice = st.selectbox("Filter by status", ["all", "success", "error"], index=0)
    with col_f2:
        module_choice = st.selectbox("Filter by module", ["all", "rag", "underwriting_ml", "api"], index=0)

    recent = telemetry.fetch_recent_logs(limit=50, status_filter=status_choice, module_filter=module_choice)
    with st.container(border=True):
        if recent:
            st.dataframe(pd.DataFrame(recent), hide_index=True, width="stretch")
        else:
            st.info(
                "No audit log events recorded yet. Run an underwriting simulation or a credit policy "
                "RAG query to populate telemetry.",
                icon=":material/info:",
            )
