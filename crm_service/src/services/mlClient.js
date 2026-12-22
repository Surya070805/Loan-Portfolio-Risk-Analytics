import { config } from "../config.js";

async function postJson(endpoint, body) {
  const url = `${config.mlApiUrl}${endpoint}`;
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(config.mlApiTimeoutMs),
  });

  if (!response.ok) {
    const text = await response.text().catch(() => "");
    const err = new Error(`ML API ${endpoint} returned ${response.status}: ${text || response.statusText}`);
    err.statusCode = 502;
    throw err;
  }

  return response.json();
}

export async function checkMlHealth() {
  const url = `${config.mlApiUrl}/health`;
  const response = await fetch(url, {
    signal: AbortSignal.timeout(4000),
  });
  if (!response.ok) {
    throw new Error(`ML API health check failed with status ${response.status}`);
  }
  return response.json();
}

export function predictCreditRisk(application) {
  return postJson("/predict", {
    loan_amnt: Number(application.loan_amnt),
    term: application.term,
    emp_length: application.emp_length,
    home_ownership: application.home_ownership,
    annual_inc: Number(application.annual_inc),
    verification_status: application.verification_status,
    purpose: application.purpose,
    addr_state: String(application.addr_state || "CA").toUpperCase(),
    dti: Number(application.dti),
    delinq_2yrs: Number(application.delinq_2yrs ?? 0),
    fico_score: Number(application.fico_score),
    revol_bal: Number(application.revol_bal ?? 10000),
    revol_util: Number(application.revol_util ?? 30),
    total_acc: Number(application.total_acc ?? 18),
  });
}

export function queryPolicyRag({ query, period_filter = "All Periods", top_k = 4, provider = "offline", api_key = "" }) {
  return postJson("/policy-query", { query, period_filter, top_k, provider, api_key });
}

export function generateAdverseAction({ applicant_name, applicant_address, cra_name = "TransUnion LLC", fico_score, reasons }) {
  return postJson("/adverse-action", {
    applicant_name,
    applicant_address,
    cra_name,
    fico_score: Math.round(Number(fico_score)),
    reasons: reasons.length ? reasons.slice(0, 4) : ["Credit profile did not meet underwriting threshold"],
  });
}
