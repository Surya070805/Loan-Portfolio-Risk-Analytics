import pandas as pd
import streamlit as st
from ui_core import load_llm_pipeline, load_portfolio_stats

lh_total_loans = load_portfolio_stats().get("total_rows", 2260668)

st.caption(
    "Hybrid dense (`all-MiniLM-L6-v2`) + BM25 Reciprocal Rank Fusion search across **2,100** "
    "metadata-enriched chunks from 2009–2025 SEC filings and CFPB Regulation B."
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
            "Quick policy questions",
            sample_queries,
            selection_mode="single",
        )
        default_query = chosen_sample or "What was the minimum FICO score required for loan approval?"
        user_query = st.text_input("Credit policy question", value=default_query)
        run_rag = st.button(
            "Search policy corpus",
            icon=":material/search:",
            type="primary",
        )

if run_rag and user_query:
    llm_provider = st.session_state.get("llm_provider", "Offline local synthesis (No key required)")
    user_api_key = st.session_state.get("user_api_key", "")

    provider_key = "offline"
    if llm_provider == "Google Gemini" and user_api_key.strip():
        provider_key = "gemini"
    elif llm_provider == "OpenAI" and user_api_key.strip():
        provider_key = "openai"

    with st.spinner("Loading Hybrid RAG & running vector + BM25 search..."):
        llm_pipeline = load_llm_pipeline()
        try:
            rag_result = llm_pipeline.run_query(
                user_query,
                period_filter=selected_period,
                top_k=top_k,
                provider=provider_key,
                api_key=user_api_key.strip(),
                endpoint="streamlit_policy_lookup",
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
                endpoint="streamlit_policy_fallback",
            )

    retrieved_chunks = rag_result["chunks"]
    analysis = rag_result["analysis"]
    grounding = rag_result["grounding"]
    metrics = rag_result["metrics"]

    if not retrieved_chunks:
        st.warning(
            "No matching clauses found. Try broadening your query or period filter.",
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
