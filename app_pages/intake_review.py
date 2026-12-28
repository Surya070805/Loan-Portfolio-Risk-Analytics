"""Authenticated review for intake applications in the shared CRM database."""

import os

import httpx
import streamlit as st


def render_review_queue():
    host = st.context.headers.get("Host", "").split(":", 1)[0].lower()
    default_origin = (
        "https://loan-portfolio-risk-analytics.vercel.app"
        if host == "lendingclub-credit-intelligence.streamlit.app"
        else "http://127.0.0.1:4000"
    )
    base_url = os.environ.get("CRM_API_URL", default_origin).rstrip("/")
    st.caption("Review applications referred by the Stage 1 scorer.")
    confirmation = st.session_state.pop("intake_resolution", None)
    if confirmation:
        st.success(confirmation)

    token = st.text_input("Reviewer bearer token", type="password", key="intake_reviewer_token")
    if not token.strip():
        return
    headers = {"Authorization": f"Bearer {token.strip()}"}
    st.button("Refresh queue")
    try:
        response = httpx.get(f"{base_url}/api/applications/review-queue", headers=headers, timeout=10)
        if response.status_code in (401, 403):
            st.error("Sign in with a valid risk manager or admin token.")
            return
        response.raise_for_status()
        applications = {row["id"]: row for row in response.json()["applications"]}
    except (httpx.HTTPError, ValueError, KeyError):
        st.error("The review queue is unavailable. Try refreshing.")
        return

    if not applications:
        st.info("No applications are waiting for review.")
        return

    def label(application_id):
        row = applications[application_id]
        channel = row["channel"].replace("_", " ").title()
        return f"{channel} · ${row['features']['loan_amnt']:,.0f} · {application_id}"

    application_id = st.selectbox("Application", list(applications), format_func=label)
    selected = applications[application_id]
    features = selected["features"]
    first, second, third = st.columns(3)
    first.metric("Logistic regression", f"{selected['lr_score']:.2%}")
    second.metric("XGBoost", f"{selected['xgb_score']:.2%}")
    third.metric("Swap type", selected["swap_type"].replace("_", " ").title())
    if selected["broker_id"]:
        st.write("Broker ID", selected["broker_id"])
    with st.expander("Application features"):
        st.table([{"Field": name, "Value": str(value)} for name, value in features.items()])

    with st.form(f"resolve-intake-{application_id}"):
        decision = st.radio("Final decision", ["APPROVED", "REJECTED"], index=None, horizontal=True)
        note = st.text_area("Review note", max_chars=500)
        submitted = st.form_submit_button("Record decision", type="primary")
    if not submitted:
        return
    if not decision or not note.strip():
        st.error("Choose a final decision and enter a review note.")
        return

    try:
        response = httpx.post(
            f"{base_url}/api/applications/{application_id}/review",
            headers=headers,
            json={"status": decision, "note": note.strip()},
            timeout=10,
        )
        if response.status_code == 409:
            st.warning("This application was already resolved. Refresh the queue.")
            return
        response.raise_for_status()
    except httpx.HTTPError:
        st.error("The decision could not be saved. Refresh the queue before retrying.")
        return

    st.session_state["intake_resolution"] = f"Saved {decision.lower()} for {application_id}."
    st.rerun()


render_review_queue()
