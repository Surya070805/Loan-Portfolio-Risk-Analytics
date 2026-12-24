import pandas as pd
import streamlit as st
from lendingclub_credit_rag import telemetry

st.caption(
    "Real-time inference latency, RAG grounding scores, and hallucination checks backed by "
    "SQLite (`lendingclub_credit_rag/telemetry.db`)."
)

summary = telemetry.get_metrics_summary()
with st.container(horizontal=True):
    st.metric("Total logged events", f"{summary['total_requests']:,}", border=True)
    st.metric(
        "Error rate",
        f"{summary['error_rate']:.1%}",
        f"{summary['error_count']} errors",
        border=True,
    )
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
    status_choice = st.segmented_control(
        "Filter by status",
        ["all", "success", "error"],
        default="all",
    )
with col_f2:
    module_choice = st.segmented_control(
        "Filter by module",
        ["all", "rag", "underwriting_ml", "api"],
        default="all",
    )

recent = telemetry.fetch_recent_logs(
    limit=50,
    status_filter=status_choice or "all",
    module_filter=module_choice or "all",
)
with st.container(border=True):
    if recent:
        st.dataframe(pd.DataFrame(recent), hide_index=True, width="stretch")
    else:
        st.info(
            "No audit log events recorded yet. Run **Loan Underwriting** or **Policy Lookup (RAG)** "
            "to populate telemetry.",
            icon=":material/info:",
        )
