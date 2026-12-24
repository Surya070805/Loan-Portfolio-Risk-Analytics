import altair as alt
import pandas as pd
import streamlit as st
from ui_core import PLATFORM_LINKS, load_portfolio_stats

lh_stats = load_portfolio_stats()

lh_total_loans = lh_stats.get("total_rows", 2260668)
lh_funded_bn = lh_stats.get("total_funded", 34.0e9) / 1e9
lh_avg_rate = lh_stats.get("avg_rate", 13.09)
lh_avg_fico = lh_stats.get("avg_fico", 700.6)
lh_matured_def = lh_stats.get("matured_default_rate", 0.1996)

# ---------------------------------------------------------
# EXECUTIVE ACTION BAR (LIVE DEPLOYMENTS AT FIRST GLANCE)
# ---------------------------------------------------------
with st.container(border=True):
    top_l, top_r = st.columns([1.3, 1.7], vertical_alignment="center")
    with top_l:
        st.markdown("**Production credit platform**")
        st.caption(
            f"Reconciled **{lh_total_loans:,}** SEC loans (**\\${lh_funded_bn:.2f}B**)  •  "
            "Live Node.js + Neon PostgreSQL CRM  •  XGBoost & Hybrid RAG"
        )
    with top_r:
        with st.container(horizontal=True, horizontal_alignment="right"):
            st.link_button(
                "Open live CRM",
                PLATFORM_LINKS["crm"],
                icon=":material/rocket_launch:",
                type="primary",
            )
            st.link_button(
                "Health JSON",
                PLATFORM_LINKS["health"],
                icon=":material/monitor_heart:",
            )
            st.link_button(
                "ML & RAG API",
                PLATFORM_LINKS["ml_api"],
                icon=":material/api:",
            )
            st.link_button(
                "GitHub",
                PLATFORM_LINKS["github"],
                icon=":material/code:",
            )

# ---------------------------------------------------------
# PORTFOLIO HEADLINE KPIS
# ---------------------------------------------------------
with st.container(horizontal=True):
    st.metric(
        "Reconciled funded loans",
        f"{lh_total_loans:,}",
        "2007–2018 complete SEC history",
        border=True,
    )
    st.metric(
        "Total funded volume",
        f"${lh_funded_bn:.2f}B",
        "Vintage $6.66B + Modern $27.34B",
        border=True,
    )
    st.metric(
        "Weighted avg interest rate",
        f"{lh_avg_rate:.2f}%",
        f"Mean borrower FICO {lh_avg_fico:.0f}",
        border=True,
    )
    st.metric(
        "Matured default rate",
        f"{lh_matured_def:.2%}",
        "Fully paid vs. charged off",
        border=True,
    )

# ---------------------------------------------------------
# EXECUTIVE PORTFOLIO CHARTS (ALTAIR)
# ---------------------------------------------------------
grade_counts = lh_stats.get("grade_counts", {})
grade_rates = lh_stats.get("grade_rates", {})
grade_matured_defaults = lh_stats.get("grade_matured_defaults", {})

if grade_counts and grade_rates:
    grades = sorted(grade_counts.keys())
    grade_df = pd.DataFrame({
        "Grade": grades,
        "Loans": [grade_counts.get(g, 0) for g in grades],
        "Share (%)": [
            round(grade_counts.get(g, 0) / max(lh_total_loans, 1) * 100, 1)
            for g in grades
        ],
        "Avg interest rate (%)": [round(grade_rates.get(g, 0), 2) for g in grades],
        "Matured default rate (%)": [
            round(grade_matured_defaults.get(g, 0) * 100, 2) for g in grades
        ],
    })

    c1, c2 = st.columns(2)
    with c1:
        with st.container(border=True):
            st.markdown("**Loan volume by credit grade (A–G)**")
            st.caption("Originated loan counts across the reconciled 2007–2018 portfolio.")
            vol_chart = (
                alt.Chart(grade_df)
                .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, color="#0F2D5C")
                .encode(
                    x=alt.X("Grade:N", title="Credit grade", axis=alt.Axis(labelAngle=0)),
                    y=alt.Y("Loans:Q", title="Funded loans", axis=alt.Axis(format="~s")),
                    tooltip=[
                        alt.Tooltip("Grade:N"),
                        alt.Tooltip("Loans:Q", format=","),
                        alt.Tooltip("Share (%):Q", format=".1f"),
                    ],
                )
                .properties(height=265)
            )
            st.altair_chart(vol_chart, width="stretch")

    with c2:
        with st.container(border=True):
            st.markdown("**Risk-based pricing vs. matured default rate (%)**")
            st.caption("Interest rates widen systematically with realized historical default risk.")
            rates_long = grade_df.melt(
                id_vars=["Grade"],
                value_vars=["Avg interest rate (%)", "Matured default rate (%)"],
                var_name="Metric",
                value_name="Percent",
            )
            risk_chart = (
                alt.Chart(rates_long)
                .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
                .encode(
                    x=alt.X("Grade:N", title="Credit grade", axis=alt.Axis(labelAngle=0)),
                    xOffset="Metric:N",
                    y=alt.Y("Percent:Q", title="Rate (%)"),
                    color=alt.Color(
                        "Metric:N",
                        scale=alt.Scale(
                            domain=["Avg interest rate (%)", "Matured default rate (%)"],
                            range=["#1D4ED8", "#B91C1C"],
                        ),
                        legend=alt.Legend(orient="top", title=None),
                    ),
                    tooltip=[
                        alt.Tooltip("Grade:N"),
                        alt.Tooltip("Metric:N"),
                        alt.Tooltip("Percent:Q", format=".2f"),
                    ],
                )
                .properties(height=265)
            )
            st.altair_chart(risk_chart, width="stretch")

# ---------------------------------------------------------
# QUICK WORKFLOW LAUNCHER (ONE-CLICK NAVIGATION)
# ---------------------------------------------------------
st.subheader("Core platform workflows", icon=":material/explore:", anchor=False)
w1, w2, w3 = st.columns(3, border=True)
with w1:
    st.markdown("**:material/gavel: Credit decisioning**")
    st.caption("Score a borrower in real time with calibrated XGBoost PD, Basel risk grade, and risk drivers.")
    st.page_link("app_pages/loan_underwriting.py", label="Open Loan Underwriting", icon=":material/arrow_forward:")
with w2:
    st.markdown("**:material/policy: Regulatory intelligence**")
    st.caption("Search 2,100 SEC 10-K, Prospectus, and CFPB Reg B chunks with verified portfolio checks.")
    st.page_link("app_pages/policy_lookup.py", label="Open Policy Lookup (RAG)", icon=":material/arrow_forward:")
with w3:
    st.markdown("**:material/description: Compliance notices**")
    st.caption("Generate downloadable CFPB Model Form C-1 adverse action notices pre-filled from scoring.")
    st.page_link("app_pages/denial_notices.py", label="Open Denial Notices (ECOA)", icon=":material/arrow_forward:")

# ---------------------------------------------------------
# MEDALLION LAKEHOUSE PIPELINE & BENCHMARKS
# ---------------------------------------------------------
st.subheader("Medallion lakehouse architecture", icon=":material/layers:", anchor=False)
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
    st.caption("Star schema (`vw_loans` + 4 dimension tables) powering Power BI & Fabric Direct Lake.")
with p4:
    st.markdown("**:material/neurology: 4. AI serving**")
    st.badge("XGBoost + RAG", color="orange")
    st.caption("Leakage-free PD scoring (~56 ms), ChromaDB + BM25 RRF search, and Reg B notices.")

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
                "Production CRM backend",
            ],
            "Traditional Pandas / cloud warehouse": [
                "1.8 GB uncompressed",
                "1.8 GB in RAM (OOM risk)",
                "0%",
                "42.5 s (cold cloud scan)",
                "Import mode (5–10 min sync)",
                "Disconnected notebook scripts",
            ],
            "Implemented stack": [
                "1.8 GB MinIO S3 object store",
                "41.8 MB Snappy/ZSTD Parquet",
                "~85%+ reduction",
                "0.85 s (DuckDB vectorized SIMD)",
                "Fabric Direct Lake (instant refresh)",
                "Node.js + Express + Neon PostgreSQL",
            ],
        }),
        hide_index=True,
        width="stretch",
    )
