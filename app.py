import streamlit as st
from ui_core import PLATFORM_LINKS

# Must be the first Streamlit call
st.set_page_config(
    page_title="LendingClub Credit Intelligence",
    page_icon=":material/account_balance:",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------------------------------------------------------
# TOP NAVIGATION — SELF-EXPLANATORY INSTITUTIONAL SECTIONS
# Only the active page executes, reducing rerun latency.
# ---------------------------------------------------------
page = st.navigation(
    [
        st.Page(
            "app_pages/portfolio_overview.py",
            title="Portfolio Overview",
            icon=":material/account_balance:",
            default=True,
        ),
        st.Page(
            "app_pages/loan_underwriting.py",
            title="Loan Underwriting",
            icon=":material/gavel:",
        ),
        st.Page(
            "app_pages/intake_review.py",
            title="Intake Review",
            icon=":material/fact_check:",
        ),
        st.Page(
            "app_pages/policy_lookup.py",
            title="Policy Lookup (RAG)",
            icon=":material/policy:",
        ),
        st.Page(
            "app_pages/denial_notices.py",
            title="Denial Notices (ECOA)",
            icon=":material/description:",
        ),
        st.Page(
            "app_pages/system_audit_logs.py",
            title="System Audit Logs",
            icon=":material/monitoring:",
        ),
    ],
    position="top",
)

# ---------------------------------------------------------
# COMPACT SIDEBAR (SYSTEM STATUS, LLM CONFIG & LIVE LINKS)
# ---------------------------------------------------------
with st.sidebar:
    st.markdown("#### :material/account_balance: LendingClub Credit")
    st.caption("Institutional risk analytics, underwriting & regulatory compliance hub.")

    st.space("small")
    st.markdown("#### :material/dns: Platform modules")
    st.badge("ChromaDB + BM25 RAG (2,100 chunks)", icon=":material/check_circle:", color="green")
    st.badge("XGBoost PD engine (lazy-loaded)", icon=":material/model_training:", color="blue")

    st.space("small")
    st.markdown("#### :material/key: Policy synthesis engine")
    llm_provider = st.selectbox(
        "LLM provider",
        [
            "Offline local synthesis (No key required)",
            "Google Gemini",
            "OpenAI",
        ],
        key="llm_provider",
    )

    user_api_key = ""
    if llm_provider == "Google Gemini":
        user_api_key = st.text_input(
            "Gemini API key",
            type="password",
            placeholder="Paste AI Studio key",
            key="user_api_key",
        )
        if not user_api_key.strip():
            st.caption("Blank key runs in offline mode.")
    elif llm_provider == "OpenAI":
        user_api_key = st.text_input(
            "OpenAI API key",
            type="password",
            placeholder="sk-...",
            key="user_api_key",
        )
        if not user_api_key.strip():
            st.caption("Blank key runs in offline mode.")
    else:
        st.session_state["user_api_key"] = ""
        st.caption("Uses reconciled Lakehouse stats + Hybrid RAG with zero API key.")

    st.space("small")
    st.markdown("#### :material/link: Connected services")
    st.link_button(
        "Node.js + PostgreSQL CRM",
        PLATFORM_LINKS["crm"],
        icon=":material/rocket_launch:",
        type="primary",
        width="stretch",
    )
    st.link_button(
        "Live System Health",
        PLATFORM_LINKS["health"],
        icon=":material/monitor_heart:",
        width="stretch",
    )
    st.link_button(
        "ML & RAG API (HF Spaces)",
        PLATFORM_LINKS["ml_api"],
        icon=":material/api:",
        width="stretch",
    )
    st.link_button(
        "GitHub Repository",
        PLATFORM_LINKS["github"],
        icon=":material/code:",
        width="stretch",
    )

    st.space("small")
    st.caption("Schema contract: `CreditPolicyAnalysis` (Pydantic)")

# Shared page header rendered once
st.title(page.title, icon=page.icon, anchor=False)

# Execute only the selected page
page.run()
