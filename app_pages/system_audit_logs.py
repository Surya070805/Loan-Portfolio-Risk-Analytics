from pathlib import Path

import pandas as pd
import streamlit as st
from lendingclub_credit_rag import telemetry

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PG_TRIAGE_SQL_PATH = PROJECT_ROOT / "sql" / "postgres_incident_triage.sql"

st.caption(
    "Real-time inference latency, RAG grounding scores, hallucination checks, and live "
    "read-only SQL diagnostics backed by SQLite (`lendingclub_credit_rag/telemetry.db`)."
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

# ---------------------------------------------------------
# SQL DIAGNOSTICS EXPLORER (LIVE READ-ONLY SQLITE TRIAGE)
# ---------------------------------------------------------
st.subheader("SQL diagnostics explorer", icon=":material/terminal:", anchor=False)
st.caption(
    "Select a triage preset to inspect the exact SQL query and execute it live in read-only mode "
    "against `audit_logs`."
)

preset_names = list(telemetry.DIAGNOSTIC_QUERIES.keys())
selected_preset = st.segmented_control(
    "Diagnostic preset",
    preset_names,
    default=preset_names[0],
    key="sql_diag_preset",
)
active_preset_name = selected_preset or preset_names[0]
active_preset = telemetry.DIAGNOSTIC_QUERIES[active_preset_name]

st.caption(active_preset["description"])
custom_mode = st.toggle(
    "Edit SQL before running (read-only SELECT / WITH)",
    value=False,
    key="sql_diag_custom_mode",
)

if custom_mode:
    sql_to_run = st.text_area(
        "Read-only SQL query",
        value=active_preset["sql"],
        height=210,
        key=f"sql_editor_{active_preset_name}",
    )
    run_clicked = st.button(
        "Run query",
        icon=":material/play_arrow:",
        type="primary",
        key="sql_diag_run_btn",
    )
    should_execute = bool(run_clicked or sql_to_run.strip() == active_preset["sql"].strip())
else:
    sql_to_run = active_preset["sql"]
    st.code(sql_to_run, language="sql")
    should_execute = True

with st.container(border=True):
    if should_execute:
        try:
            diag_rows = telemetry.run_readonly_sql(sql_to_run, max_rows=200)
            if diag_rows:
                st.caption(f"Returned {len(diag_rows):,} row(s) (read-only SQLite URI mode).")
                st.dataframe(pd.DataFrame(diag_rows), hide_index=True, width="stretch")
            else:
                st.info(
                    "Query executed successfully and returned **0 rows**. "
                    "No matching incidents/events found for this filter.",
                    icon=":material/check_circle:",
                )
        except Exception as exc:
            st.error(f"Query blocked or failed: {exc}", icon=":material/error:")

# ---------------------------------------------------------
# RECENT RAW AUDIT LOG STREAM
# ---------------------------------------------------------
st.subheader("Recent audit log events", icon=":material/list_alt:", anchor=False)
col_f1, col_f2 = st.columns(2)
with col_f1:
    status_choice = st.segmented_control(
        "Filter by status",
        ["all", "success", "error"],
        default="all",
        key="audit_status_filter",
    )
with col_f2:
    module_choice = st.segmented_control(
        "Filter by module",
        ["all", "rag", "underwriting_ml", "api"],
        default="all",
        key="audit_module_filter",
    )

recent = telemetry.fetch_recent_logs(
    limit=50,
    status_filter=status_choice or "all",
    module_filter=module_choice or "all",
)
with st.container(border=True):
    if recent:
        st.dataframe(
            pd.DataFrame(recent),
            column_config={
                "total_ms": st.column_config.NumberColumn("Total (ms)", format="%.1f"),
                "retrieval_ms": st.column_config.NumberColumn("Retrieval (ms)", format="%.1f"),
                "generation_ms": st.column_config.NumberColumn("Generation (ms)", format="%.1f"),
                "grounding_score": st.column_config.ProgressColumn(
                    "Grounding",
                    min_value=0.0,
                    max_value=1.0,
                    format="%.0f%%",
                ),
                "predicted_pd": st.column_config.NumberColumn("PD", format="%.4f"),
            },
            hide_index=True,
            width="stretch",
        )
    else:
        st.info(
            "No audit log events recorded yet. Run **Loan Underwriting** or **Policy Lookup (RAG)** "
            "to populate telemetry.",
            icon=":material/info:",
        )

# ---------------------------------------------------------
# POSTGRESQL CRM INCIDENT TRIAGE SQL REFERENCE
# ---------------------------------------------------------
if PG_TRIAGE_SQL_PATH.exists():
    with st.expander(
        "PostgreSQL CRM incident triage SQL (`sql/postgres_incident_triage.sql`)",
        icon=":material/database:",
    ):
        st.caption(
            "Production triage queries for the Node.js + Neon PostgreSQL CRM "
            "(`webhook_deliveries`, `loan_leads`, `lead_events`, `policy_checks`)."
        )
        st.code(PG_TRIAGE_SQL_PATH.read_text(encoding="utf-8"), language="sql")
