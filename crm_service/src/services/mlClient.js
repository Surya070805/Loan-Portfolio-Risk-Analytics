import { config } from "../config.js";
import { CircuitBreaker } from "./circuitBreaker.js";

const mlCircuitBreaker = new CircuitBreaker({
  name: "ml_api",
  failureThreshold: 3,
  cooldownMs: 15000,
});

export function getCircuitBreakerStatus() {
  return mlCircuitBreaker.snapshot();
}

function isGradioSpace(url) {
  return url.includes(".hf.space");
}

function normalizeBaseUrl(url) {
  return url.replace(/\/(api|ml)\/?$/, "").replace(/\/+$/, "");
}

export async function callGradioEndpoint(endpointName, args = [], traceId = null, options = {}) {
  const base = normalizeBaseUrl(options.url || config.mlApiUrl);
  const headers = { "Content-Type": "application/json" };
  if (traceId) headers["X-Request-ID"] = traceId;
  if (options.token) headers.Authorization = `Bearer ${options.token}`;
  const startRes = await fetch(`${base}/gradio_api/call/${endpointName}`, {
    method: "POST",
    headers,
    body: JSON.stringify({ data: args }),
    signal: options.signal || AbortSignal.timeout(config.mlApiTimeoutMs),
    redirect: "error",
  });

  if (!startRes.ok) {
    const text = await startRes.text().catch(() => "");
    const err = new Error(`Gradio ${endpointName} start failed (${startRes.status}): ${text}`);
    err.statusCode = 502;
    throw err;
  }

  const { event_id } = await startRes.json();
  if (!event_id) {
    const err = new Error(`Gradio ${endpointName} did not return an event_id`);
    err.statusCode = 502;
    throw err;
  }

  const sseRes = await fetch(`${base}/gradio_api/call/${endpointName}/${event_id}`, {
    headers,
    signal: options.signal || AbortSignal.timeout(config.mlApiTimeoutMs),
    redirect: "error",
  });
  if (!sseRes.ok) {
    const err = new Error(`Gradio ${endpointName} stream failed (${sseRes.status})`);
    err.statusCode = 502;
    throw err;
  }

  const sseText = await sseRes.text();
  const dataLines = sseText
    .split(/\r?\n/)
    .filter((line) => line.startsWith("data:"))
    .map((line) => line.slice(5).trim());

  if (!dataLines.length) {
    const err = new Error(`Gradio ${endpointName} returned empty SSE response: ${sseText.slice(0, 200)}`);
    err.statusCode = 502;
    throw err;
  }

  const payload = JSON.parse(dataLines[dataLines.length - 1]);
  const first = Array.isArray(payload) ? payload[0] : payload;
  return typeof first === "string" ? JSON.parse(first) : first;
}

async function postJson(endpoint, body, traceId = null) {
  const url = `${config.mlApiUrl}${endpoint}`;
  const headers = { "Content-Type": "application/json" };
  if (traceId) headers["X-Request-ID"] = traceId;
  const response = await fetch(url, {
    method: "POST",
    headers,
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
  if (isGradioSpace(config.mlApiUrl)) {
    return callGradioEndpoint("health", []);
  }
  const url = `${config.mlApiUrl}/health`;
  const response = await fetch(url, {
    signal: AbortSignal.timeout(4000),
  });
  if (!response.ok) {
    throw new Error(`ML API health check failed with status ${response.status}`);
  }
  return response.json();
}

export function predictCreditRisk(application, { traceId = null } = {}) {
  const payload = {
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
  };

  if (isGradioSpace(config.mlApiUrl)) {
    return mlCircuitBreaker.execute(() => callGradioEndpoint("predict", [JSON.stringify(payload)], traceId));
  }
  return mlCircuitBreaker.execute(() => postJson("/predict", payload, traceId));
}

export function queryPolicyRag({ query, period_filter = "All Periods", top_k = 4, provider = "offline", api_key = "", traceId = null }) {
  const payload = { query, period_filter, top_k, provider, api_key };
  if (isGradioSpace(config.mlApiUrl)) {
    return mlCircuitBreaker.execute(() => callGradioEndpoint("policy_query", [JSON.stringify(payload)], traceId));
  }
  return mlCircuitBreaker.execute(() => postJson("/policy-query", payload, traceId));
}

export function generateAdverseAction({ applicant_name, applicant_address, cra_name = "TransUnion LLC", fico_score, reasons, traceId = null }) {
  const payload = {
    applicant_name,
    applicant_address,
    cra_name,
    fico_score: Math.round(Number(fico_score)),
    reasons: reasons.length ? reasons.slice(0, 4) : ["Credit profile did not meet underwriting threshold"],
  };
  if (isGradioSpace(config.mlApiUrl)) {
    return mlCircuitBreaker.execute(() => callGradioEndpoint("adverse_action", [JSON.stringify(payload)], traceId));
  }
  return mlCircuitBreaker.execute(() => postJson("/adverse-action", payload, traceId));
}
