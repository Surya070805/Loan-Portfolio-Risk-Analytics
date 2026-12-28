const presets = {
  prime: { full_name: "Maya Lin", loan_amnt: 12000, annual_inc: 130000, fico_score: 785, dti: 10.5, revol_util: 12, delinq_2yrs: 0 },
  review: { full_name: "Rohan Verma", loan_amnt: 18000, annual_inc: 62000, fico_score: 655, dti: 29, revol_util: 64, delinq_2yrs: 1 },
  decline: { full_name: "Jordan Lee", loan_amnt: 25000, annual_inc: 36000, fico_score: 590, dti: 43, revol_util: 92, delinq_2yrs: 3 },
};

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function applyPreset(key) {
  const form = document.getElementById("leadForm");
  if (!presets[key] || !form) return;
  Object.entries(presets[key]).forEach(([k, v]) => {
    if (form[k]) form[k].value = v;
  });
}

async function checkHealth() {
  try {
    const res = await fetch("/health");
    const data = await res.json();
    const dbEl = document.getElementById("dbStatus");
    const mlEl = document.getElementById("mlStatus");
    const dbUp = ["up", "ok"].includes(data.dependencies?.postgresql?.status);
    const mlUp = ["up", "ok"].includes(data.dependencies?.fastapi_ml?.status);
    dbEl.textContent = dbUp ? "PostgreSQL: online" : "PostgreSQL: offline";
    dbEl.className = "pill " + (dbUp ? "ok" : "err");
    mlEl.textContent = mlUp ? "FastAPI ML: online" : "FastAPI ML: offline";
    mlEl.className = "pill " + (mlUp ? "ok" : "err");
  } catch {}
}

async function loadStats() {
  try {
    const res = await fetch("/api/leads/stats");
    if (!res.ok) return;
    const { summary } = await res.json();
    document.getElementById("kpiLeads").textContent = summary.total_leads.toLocaleString();
    document.getElementById("kpiVol").textContent = "$" + Math.round(summary.total_requested_volume).toLocaleString();
    document.getElementById("kpiPd").textContent = summary.avg_pd_pct.toFixed(1) + "%";
    document.getElementById("kpiFico").textContent = summary.avg_fico.toFixed(0);
  } catch {}
}

const reviewPageSize = 50;
let reviewOffset = 0;
let reviewedLead;
let listRequest = 0;
const reviewDialog = document.getElementById("reviewDialog");
const reviewForm = document.getElementById("reviewForm");

function openReviewQueue() {
  document.getElementById("stageFilter").value = "MANUAL_REVIEW";
  document.getElementById("searchBox").value = "";
  loadLeads();
}

function reviewDescription(lead) {
  const comparison = lead.review_context?.comparison;
  if (!comparison?.champion || !comparison.challenger) return "Manual review required";
  const describe = (side) => `${side.stage.replaceAll("_", " ")} (${(side.score * 100).toFixed(1)}%)`;
  return `XGBoost ${describe(comparison.champion)} · Logistic ${describe(comparison.challenger)}`;
}

async function loadLeads(offset = 0) {
  const request = ++listRequest;
  const stage = document.getElementById("stageFilter").value;
  const search = document.getElementById("searchBox").value;
  const params = new URLSearchParams();
  if (stage) params.set("stage", stage);
  if (search) params.set("search", search);
  const isQueue = stage === "MANUAL_REVIEW";
  const prevButton = document.getElementById("prevReview");
  const nextButton = document.getElementById("nextReview");
  prevButton.hidden = nextButton.hidden = true;
  if (isQueue) {
    params.set("offset", Math.max(offset, 0));
    params.set("limit", reviewPageSize + 1);
  }

  const tbody = document.getElementById("leadsBody");
  try {
    const res = await fetch("/api/leads?" + params.toString());
    if (!res.ok) throw new Error("Database unavailable");
    const { leads, role_scope } = await res.json();
    if (request !== listRequest) return;
    reviewOffset = offset;
    prevButton.hidden = !isQueue || offset <= 0;
    nextButton.hidden = !isQueue || leads.length <= reviewPageSize;
    if (!leads.length) {
      tbody.innerHTML = '<tr><td colspan="6" style="color:var(--muted);">No matching leads.</td></tr>';
      return;
    }
    tbody.innerHTML = leads.slice(0, reviewPageSize).map((l, index) => `
      <tr>
        <td><strong>${escapeHtml(l.full_name)}</strong><br><span style="color:var(--muted);font-size:11px;">${escapeHtml(l.email || l.phone || "")}</span></td>
        <td>$${Number(l.loan_amnt).toLocaleString()}</td>
        <td>${Number(l.fico_score).toFixed(0)} / ${Number(l.dti).toFixed(1)}%</td>
        <td>${l.predicted_pd != null ? (Number(l.predicted_pd) * 100).toFixed(1) + "%" : "—"}<br><span style="color:var(--muted);font-size:11px;">${escapeHtml(l.risk_grade || "Unscored")}</span></td>
        <td><span class="badge ${escapeHtml(l.stage)}">${escapeHtml(l.stage.replace("_", " "))}</span>
          ${l.stage === "MANUAL_REVIEW" ? `<br><small>${escapeHtml(reviewDescription(l))}</small>` : ""}
          ${l.stage === "MANUAL_REVIEW" && ["admin", "risk_manager"].includes(role_scope)
            ? `<br><button type="button" class="secondary" data-review-index="${index}">Resolve</button>` : ""}
        </td>
        <td>${escapeHtml(l.assigned_agent || "Unassigned")}</td>
      </tr>
    `).join("");
    tbody.querySelectorAll("[data-review-index]").forEach((button) => {
      button.addEventListener("click", () => {
        reviewedLead = leads[Number(button.dataset.reviewIndex)];
        reviewForm.reset();
        document.getElementById("reviewError").textContent = "";
        document.getElementById("reviewSummary").textContent =
          `${reviewedLead.full_name} · ${reviewDescription(reviewedLead)}`;
        reviewDialog.showModal();
      });
    });
  } catch (err) {
    if (request !== listRequest) return;
    tbody.innerHTML = `<tr><td colspan="6" style="color:var(--red-tx);">${escapeHtml(err.message)} — start PostgreSQL to persist leads.</td></tr>`;
  }
}

async function loadWebhooks() {
  try {
    const res = await fetch("/api/webhooks");
    if (!res.ok) return;
    const { webhooks } = await res.json();
    const el = document.getElementById("hooksList");
    if (!webhooks.length) {
      el.textContent = "No webhooks registered yet.";
      return;
    }
    el.innerHTML = webhooks.map((w) =>
      `<div style="padding:6px 0;border-bottom:1px solid var(--border);"><strong>${escapeHtml(w.name)}</strong> → <code>${escapeHtml(w.target_url)}</code> (${escapeHtml(w.events.join(", "))})</div>`
    ).join("");
  } catch {}
}

function refreshAll() {
  checkHealth();
  loadStats();
  loadLeads();
  loadWebhooks();
}

// Bind all events cleanly (zero inline JS handlers — strict CSP compatible)
document.querySelectorAll("[data-preset]").forEach((btn) => {
  btn.addEventListener("click", () => applyPreset(btn.dataset.preset));
});
document.getElementById("stageFilter")?.addEventListener("change", () => loadLeads());
document.getElementById("searchBox")?.addEventListener("input", () => loadLeads());
document.getElementById("reviewQueueBtn")?.addEventListener("click", openReviewQueue);
document.getElementById("refreshAllBtn")?.addEventListener("click", refreshAll);
document.getElementById("prevReview")?.addEventListener("click", () => loadLeads(reviewOffset - reviewPageSize));
document.getElementById("nextReview")?.addEventListener("click", () => loadLeads(reviewOffset + reviewPageSize));
document.getElementById("cancelReviewBtn")?.addEventListener("click", () => reviewDialog.close());

reviewForm?.addEventListener("submit", async (event) => {
  event.preventDefault();
  const submit = reviewForm.querySelector('button[type="submit"]');
  submit.disabled = true;
  const error = document.getElementById("reviewError");
  error.textContent = "";
  try {
    const response = await fetch(`/api/leads/${encodeURIComponent(reviewedLead.id)}/review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ...Object.fromEntries(new FormData(reviewForm)),
        scoring_request: reviewedLead.ml_request_id ?? null,
      }),
    });
    if (!response.ok) throw new Error((await response.json()).error || "Could not save review");
    reviewDialog.close();
    document.getElementById("reviewMessage").textContent = "Review saved.";
    loadStats();
    loadLeads();
  } catch (err) {
    error.textContent = err.message;
  } finally {
    submit.disabled = false;
  }
});

document.getElementById("leadForm")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  const body = Object.fromEntries(fd.entries());
  const msg = document.getElementById("formMsg");
  msg.textContent = "Submitting & scoring via FastAPI...";
  try {
    const res = await fetch("/api/leads", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Failed to create lead");
    msg.textContent = data.warning
      ? `Saved (${data.warning})`
      : `Lead saved & scored: ${data.lead.risk_grade} → ${data.lead.stage}`;
    refreshAll();
  } catch (err) {
    msg.textContent = "Error: " + err.message;
  }
});

document.getElementById("hookForm")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.target).entries());
  const res = await fetch("/api/webhooks", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    document.getElementById("hooksList").textContent = `Blocked: ${err.detail || err.error || res.status}`;
    return;
  }
  e.target.reset();
  loadWebhooks();
});

refreshAll();
