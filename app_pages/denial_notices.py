import streamlit as st

st.caption(
    "Generates compliant **CFPB Model Form C-1** notices (Equal Credit Opportunity Act / "
    "Regulation B, 12 C.F.R. Part 1002) for declined or adverse-action applicants."
)

applicant = st.session_state.get("applicant_input", {})
if applicant:
    st.info(
        f"Auto-synced from your latest **Loan Underwriting** run "
        f"(FICO {int(applicant.get('fico_score', 0))}, "
        f"PD {st.session_state.get('predicted_pd', 0):.1%}, "
        f"{st.session_state.get('decision', '')}).",
        icon=":material/sync:",
    )
else:
    st.caption("Showing a sample declined applicant. Run **Loan Underwriting** to auto-populate with live results.")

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
        app_addr = st.text_input(
            "Applicant address",
            value="1248 Market Street, San Francisco, CA 94103",
        )
        app_date = st.date_input("Notice date")

    with col_a2:
        cra_name = st.selectbox(
            "Consumer reporting agency (CRA)",
            [
                "TransUnion LLC",
                "Experian Information Solutions",
                "Equifax Information Services",
            ],
        )
        app_fico = st.number_input(
            "Disclosed credit score",
            value=int(applicant.get("fico_score", 615)),
        )
        app_pd = st.number_input(
            "Estimated probability of default (%)",
            value=float(st.session_state.get("predicted_pd", 0.315) * 100),
            format="%.1f",
        )

    st.markdown("##### Principal reasons for adverse action (max 4 per ECOA)")
    col_r1, col_r2 = st.columns(2)
    with col_r1:
        reason1 = st.text_input(
            "Reason 1",
            value=reasons[0] if len(reasons) > 0 else "Excessive debt-to-income ratio",
        )
        reason2 = st.text_input(
            "Reason 2",
            value=reasons[1] if len(reasons) > 1 else "Credit score below minimum underwriting guidelines",
        )
    with col_r2:
        reason3 = st.text_input(
            "Reason 3",
            value=reasons[2] if len(reasons) > 2 else "Proportion of revolving balance to credit limit too high",
        )
        reason4 = st.text_input(
            "Reason 4",
            value=reasons[3] if len(reasons) > 3 else "Insufficient unencumbered cash flow",
        )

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
    st.markdown("**Generated legal notice preview**")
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
