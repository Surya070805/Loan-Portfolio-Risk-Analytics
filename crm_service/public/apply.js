const el = (id) => document.getElementById(id);
const form = el("application-form");
const fields = [
  ["term", "Loan term", [["36", "36 months"], ["60", "60 months"]]],
  ["purpose", "Loan purpose", [
    ["debt_consolidation", "Debt consolidation"], ["credit_card", "Credit card"],
    ["home_improvement", "Home improvement"], ["major_purchase", "Major purchase"],
    ["small_business", "Small business"],
  ]],
  ["annual_inc", "Annual income ($)", [0.01, 100000000, 0.01]],
  ["emp_length", "Employment length", [
    ["< 1 year", "Less than one year"], ...Array.from({ length: 9 }, (_, i) => {
      const label = i === 0 ? "1 year" : `${i + 1} years`;
      return [label, label];
    }), ["10+ years", "10+ years"], ["n/a", "Not reported"],
  ]],
  ["home_ownership", "Home ownership", [["RENT", "Rent"], ["MORTGAGE", "Mortgage"], ["OWN", "Own"]]],
  ["dti", "Debt-to-income ratio (%)", [0, 100, 0.01]],
  ["fico_range_low", "FICO score (lower bound)", [300, 850, 1]],
  ["delinq_2yrs", "Delinquencies in 2 years", [0, 100, 1]],
  ["inq_last_6mths", "Inquiries in 6 months", [0, 100, 1]],
  ["open_acc", "Open credit accounts", [0, 200, 1]],
  ["pub_rec", "Public records", [0, 100, 1]],
  ["revol_bal", "Revolving balance ($)", [0, 100000000, 0.01]],
  ["revol_util", "Revolving utilization (%)", [0, 200, 0.01]],
  ["total_acc", "Total credit accounts", [1, 200, 1]],
];
const fieldNames = ["loan_amnt", ...fields.map(([name]) => name)];
const numeric = new Set(fieldNames.filter((name) => !["purpose", "home_ownership", "emp_length"].includes(name)));
for (const [index, [name, title, values]] of fields.entries()) {
  const label = document.createElement("label");
  label.textContent = title;
  const isSelect = Array.isArray(values[0]);
  const input = document.createElement(isSelect ? "select" : "input");
  input.name = name;
  input.required = true;
  if (isSelect) {
    input.add(new Option("Select an option", ""));
    for (const [value, caption] of values) input.add(new Option(caption, value));
  } else {
    input.type = "number";
    [input.min, input.max, input.step] = values;
  }
  label.append(input);
  el(index < 5 ? "loan-fields" : "credit-fields").append(label);
}

const common = {
  term: 36, purpose: "debt_consolidation", emp_length: "5 years", home_ownership: "RENT",
  inq_last_6mths: 1, open_acc: 9, pub_rec: 0, revol_bal: 12000, total_acc: 20,
};
const prime = { loan_amnt: 12000, annual_inc: 130000, fico_range_low: 785, dti: 10.5, revol_util: 12, delinq_2yrs: 0 };
const personas = {
  prime,
  risk: { loan_amnt: 15000, annual_inc: 85000, fico_range_low: 590, dti: 32, revol_util: 90, delinq_2yrs: 3 },
  swap: { loan_amnt: 8000, annual_inc: 113000, fico_range_low: 647, dti: 35, revol_util: 38,
    delinq_2yrs: 1, emp_length: "2 years", home_ownership: "MORTGAGE", revol_bal: 10000, total_acc: 15 },
  block: { ...prime, inq_last_6mths: 5 },
};

const statuses = {
  APPROVED: "Conditionally pre-approved",
  PRE_APPROVED: "Conditionally pre-approved",
  REJECTED: "Declined",
  MANUAL_REVIEW: "Awaiting manual review",
  DECLINED_STAGE_0: "Stopped during intake",
  SCORING: "Scoring in progress",
  SCORING_UNAVAILABLE: "Awaiting manual review",
};
const policyReasons = {
  RECENT_CREDIT_INQUIRIES: "Recent credit inquiries exceed the intake limit.",
  DEBT_TO_INCOME_LIMIT: "Debt-to-income ratio exceeds the intake limit.",
  REQUESTED_AMOUNT_TO_INCOME_LIMIT: "The requested amount exceeds the income-based intake limit.",
  CREDIT_SCORE_MINIMUM: "Credit score is below the intake minimum.",
  PUBLIC_RECORDS_LIMIT: "Public records exceed the intake limit.",
};
const loadedAt = new Date().toISOString();
const startedAt = performance.now();
let sessionId = crypto.randomUUID();
try {
  sessionId = sessionStorage.getItem("intake-session") || sessionId;
  sessionStorage.setItem("intake-session", sessionId);
} catch {
  // The current page keeps its session ID when browser storage is unavailable.
}
let pasteCount = 0;
let view = "direct";
let batchRows = [];
let busy = false;
let lookupRequest = 0;

el("form-panel").addEventListener("paste", () => { pasteCount += 1; });
const telemetry = () => ({
  session_id: sessionId, form_loaded_at: loadedAt,
  time_to_submit_ms: Math.round(performance.now() - startedAt), paste_count: pasteCount,
});

function setView(next, focus = false) {
  if (busy && next !== view) return;
  view = next;
  for (const key of ["direct", "broker", "track"]) {
    const tab = el(`tab-${key}`);
    tab.setAttribute("aria-selected", String(key === next));
    tab.tabIndex = key === next ? 0 : -1;
    if (focus && key === next) tab.focus();
  }
  el("form-panel").hidden = next === "track";
  el("track-panel").hidden = next !== "track";
  if (next !== "track") el("form-panel").setAttribute("aria-labelledby", `tab-${next}`);
  el("broker-field").hidden = el("batch-panel").hidden = next !== "broker";
  el("broker-id").required = next === "broker";
  el("form-title").textContent = next === "broker" ? "Partner application" : "Loan application";
}

const tabNames = ["direct", "broker", "track"];
for (const [index, name] of tabNames.entries()) {
  const tab = el(`tab-${name}`);
  tab.addEventListener("click", () => setView(name));
  tab.addEventListener("keydown", (event) => {
    const moves = { ArrowLeft: (index + 2) % 3, ArrowRight: (index + 1) % 3, Home: 0, End: 2 };
    if (!(event.key in moves)) return;
    event.preventDefault();
    setView(tabNames[moves[event.key]], true);
  });
}
el("loan-slider").addEventListener("input", (event) => { el("loan-amount").value = event.target.value; });
el("loan-amount").addEventListener("input", (event) => { el("loan-slider").value = event.target.value; });
el("persona").addEventListener("change", (event) => {
  const profile = personas[event.target.value];
  if (!profile) return;
  for (const [name, value] of Object.entries({ ...common, ...profile })) form.elements.namedItem(name).value = value;
  el("loan-slider").value = profile.loan_amnt;
});

function normalize(row) {
  if (!row || typeof row !== "object" || Array.isArray(row)) throw new Error("Each row must be an application.");
  return Object.fromEntries(fieldNames.map((name) => {
    const value = typeof row[name] === "string" ? row[name].trim() : row[name];
    if (value === "" || value === null || value === undefined) throw new Error(`Missing ${name}.`);
    if (!numeric.has(name)) {
      if (typeof value !== "string") throw new Error(`${name} must be text.`);
      return [name, value];
    }
    const number = typeof value === "number" || typeof value === "string" ? Number(value) : NaN;
    if (!Number.isFinite(number)) throw new Error(`${name} must be a number.`);
    return [name, number];
  }));
}

async function api(path, body) {
  const response = await fetch(`/api/applications${path}`, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (!data.application_id) {
    const detail = data.details?.[0];
    throw new Error(detail ? `${detail.path} · ${detail.message}` : data.error || "The application service is unavailable.");
  }
  return data;
}

let lastNoticeText = "";
let lastNoticeAppId = "";

function renderStatus(result) {
  el("decision").hidden = false;
  const shownKey = result.display_status || result.status;
  el("decision-status").textContent = statuses[shownKey] ?? shownKey;
  el("decision-id").textContent = result.application_id;
  el("copy-id").textContent = "Copy ID";
  el("track-id").value = result.application_id;
  el("decision-message").textContent = result.message || policyReasons[result.policy_reason] || "";
  const blocked = result.stage0_status === "REJECTED";
  const scoring = ["SCORING", "SCORING_UNAVAILABLE"].includes(result.status);
  const isDeclined = result.status === "REJECTED" || result.reason_code === "STAGE0_KNOCKOUT";
  const isPreApproved = result.status === "APPROVED" || shownKey === "PRE_APPROVED";
  const stage2Label = blocked ? "Stopped" : scoring ? "Pending"
    : isPreApproved ? "Pre-approved" : statuses[result.status];
  const stage3Label = isDeclined ? "Not required" : blocked || scoring ? "Waiting" : "Pending KYC & docs";
  const stage3Class = isDeclined ? "" : (isPreApproved || result.status === "MANUAL_REVIEW") ? "active" : "";

  const steps = [
    ["Stage 0 · Policy Shield", blocked ? "Stopped" : "Passed", blocked ? "blocked" : "done"],
    ["Stage 1 · Dual-Model PD", blocked ? "Skipped" : scoring ? statuses[result.status] : "Complete",
      blocked ? "" : scoring ? "active" : "done"],
    ["Stage 2 · Conditional Decision", stage2Label,
      blocked ? "blocked" : scoring ? "" : result.status === "MANUAL_REVIEW" ? "active" : isDeclined ? "blocked" : "done"],
    ["Stage 3 · KYC & Docs", stage3Label, stage3Class],
  ];
  el("pipeline").replaceChildren(...steps.map(([title, caption, style]) => {
    const item = document.createElement("li");
    const text = document.createElement("span");
    text.textContent = title;
    item.className = style;
    item.append(text, caption);
    return item;
  }));

  const verifySteps = Array.isArray(result.verification_steps) ? result.verification_steps : [];
  el("verification-panel").hidden = verifySteps.length === 0;
  el("verification-list").replaceChildren(...verifySteps.map((step) => {
    const li = document.createElement("li");
    li.textContent = `${step.label} — ${step.status}`;
    return li;
  }));

  const reasonList = Array.isArray(result.principal_reasons) ? result.principal_reasons : [];
  el("adverse-panel").hidden = !(isDeclined && reasonList.length > 0);
  el("reasons-list").replaceChildren(...reasonList.map((text) => {
    const li = document.createElement("li");
    li.textContent = text;
    return li;
  }));
  lastNoticeText = result.adverse_action_notice || "";
  lastNoticeAppId = result.application_id || "application";
  el("download-notice").hidden = !lastNoticeText;
}

function showTracking(result) {
  lookupRequest += 1;
  el("track-error").textContent = "";
  renderStatus(result);
  setView("track", true);
}
function setBusy(value) {
  busy = value;
  el("submit-application").disabled = value;
  el("batch-submit").disabled = value || batchRows.length === 0;
  el("batch-file").disabled = value;
}
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy) return;
  const info = telemetry();
  const data = Object.fromEntries(new FormData(form));
  const partner = view === "broker";
  setBusy(true);
  el("form-error").textContent = "";
  el("submit-application").textContent = "Submitting…";
  let result;
  try {
    result = await api("/submit", {
      features: normalize(data), metadata: info, channel: partner ? "BROKER_PARTNER" : "DIRECT_CUSTOMER",
      ...(partner && { broker_id: data.broker_id.trim() }),
    });
  } catch (error) {
    el("form-error").textContent = error.message;
  } finally {
    el("submit-application").textContent = "Submit application";
    setBusy(false);
  }
  if (result) showTracking(result);
});

el("track-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const id = el("track-id").value.trim();
  const current = ++lookupRequest;
  el("track-error").textContent = "";
  try {
    const result = await api(`/${encodeURIComponent(id)}`);
    if (current === lookupRequest) renderStatus(result);
  } catch (error) {
    if (current !== lookupRequest) return;
    el("decision").hidden = true;
    el("track-error").textContent = error.message;
  }
});
el("copy-id").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(el("decision-id").textContent);
    el("copy-id").textContent = "Copied";
  } catch {
    el("track-id").select();
  }
});
el("download-notice")?.addEventListener("click", () => {
  if (!lastNoticeText) return;
  const blob = new Blob([lastNoticeText], { type: "text/plain;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `ECOA-Form-C1-${lastNoticeAppId.slice(0, 8)}.txt`;
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
});

function parseCsv(text) {
  // CSV rows can include quoted fields, escaped quotes, and CRLF.
  const records = [];
  let row = [];
  let field = "";
  let quoted = false;
  let closedQuote = false;
  const endField = () => {
    row.push(field.trim());
    field = "";
    closedQuote = false;
  };
  const endRow = () => {
    endField();
    if (row.some(Boolean)) records.push(row);
    row = [];
  };
  for (let index = 0; index < text.length; index += 1) {
    const char = text[index];
    if (quoted) {
      if (char !== '"') field += char;
      else if (text[index + 1] === '"') { field += '"'; index += 1; }
      else { quoted = false; closedQuote = true; }
    } else if (char === ",") endField();
    else if (char === "\n" || char === "\r") {
      endRow();
      if (char === "\r" && text[index + 1] === "\n") index += 1;
    } else if (closedQuote) {
      if (!/\s/.test(char)) throw new Error("Unexpected text after a quoted CSV field.");
    } else if (char === '"') {
      if (field) throw new Error("Unexpected quote in a CSV field.");
      quoted = true;
    } else field += char;
  }
  if (quoted) throw new Error("A quoted CSV field is missing its closing quote.");
  endRow();
  const [header = [], ...rows] = records;
  if (new Set(header).size !== header.length || fieldNames.some((name) => !header.includes(name))) {
    throw new Error("Use the column names in the sample CSV.");
  }
  return rows.map((values, index) => {
    if (values.length !== header.length) throw new Error(`Row ${index + 1} has the wrong number of columns.`);
    return Object.fromEntries(header.map((name, column) => [name, values[column]]));
  });
}

const batchStatus = el("batch-status");
let fileRequest = 0;
async function loadFile(file) {
  if (busy || !file) return;
  const current = ++fileRequest;
  batchRows = [];
  el("batch-submit").disabled = true;
  el("batch-table").hidden = true;
  try {
    if (file.size > 256_000) throw new Error("Upload a file under 256 KB.");
    if (!/\.(csv|json)$/i.test(file.name)) throw new Error("Choose a CSV or JSON file.");
    const text = (await file.text()).replace(/^\uFEFF/, "");
    if (current !== fileRequest) return;
    const parsed = /\.json$/i.test(file.name) ? JSON.parse(text) : parseCsv(text);
    if (!Array.isArray(parsed) || parsed.length < 1 || parsed.length > 10) {
      throw new Error("Include between 1 and 10 applications.");
    }
    batchRows = parsed.map((row, index) => {
      try { return { features: normalize(row) }; }
      catch (error) { return { error: `Row ${index + 1} · ${error.message}` }; }
    });
    batchStatus.textContent = `${batchRows.length} rows ready to check.`;
    el("batch-submit").disabled = false;
  } catch (error) {
    if (current === fileRequest) batchStatus.textContent = error.message;
  }
}

const dropzone = el("dropzone");
el("batch-file").addEventListener("change", (event) => loadFile(event.target.files[0]));
dropzone.addEventListener("dragover", (event) => { event.preventDefault(); dropzone.classList.add("dragging"); });
dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragging"));
dropzone.addEventListener("drop", (event) => {
  event.preventDefault();
  dropzone.classList.remove("dragging");
  loadFile(event.dataTransfer.files[0]);
});

el("batch-submit").addEventListener("click", async () => {
  const broker = el("broker-id");
  if (busy || !batchRows.length || !broker.reportValidity()) return;
  setBusy(true);
  const key = broker.value.trim();
  const table = el("batch-body");
  const info = telemetry();
  const rows = batchRows.map((item, index) => {
    const tr = table.insertRow();
    tr.insertCell().textContent = String(index + 1);
    const statusCell = tr.insertCell();
    const idCell = tr.insertCell();
    statusCell.textContent = "Submitting…";
    return { item, statusCell, idCell };
  });
  // Remove prior output once the new rows have been built.
  while (table.rows.length > rows.length) table.deleteRow(0);
  el("batch-table").hidden = false;
  let completed = 0;
  batchStatus.textContent = `0 of ${rows.length} rows processed`;
  await Promise.all(rows.map(async ({ item, statusCell, idCell }) => {
    try {
      if (item.error) throw new Error(item.error);
      const result = await api("/submit", {
        channel: "BROKER_PARTNER", broker_id: key, features: item.features, metadata: info,
      });
      statusCell.textContent = statuses[result.status] ?? result.status;
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = result.application_id;
      button.addEventListener("click", () => {
        if (!busy) showTracking(result);
      });
      idCell.append(button);
    } catch (error) {
      statusCell.textContent = error.message;
    } finally {
      completed += 1;
      batchStatus.textContent = `${completed} of ${rows.length} rows processed`;
    }
  }));
  batchRows = [];
  el("batch-file").value = "";
  setBusy(false);
});
