import crypto from "node:crypto";
import { Router } from "express";
import { z } from "zod";
import { pool } from "../db.js";
import { validateBody } from "../middleware/validate.js";
import { maskLeadPii, requireRole } from "../middleware/auth.js";
import { generateAdverseAction, predictCreditRisk } from "../services/mlClient.js";
import { dispatchWebhookEvent } from "../services/webhookService.js";

const router = Router();

function hashPayload(payload) {
  return crypto.createHash("sha256").update(JSON.stringify(payload)).digest("hex");
}

async function lookupIdempotencyKey(key) {
  try {
    const res = await pool.query(
      `SELECT request_hash, response_status, response_body
       FROM idempotency_keys
       WHERE idempotency_key = $1 AND expires_at > NOW()`,
      [key]
    );
    return res.rows[0] || null;
  } catch (err) {
    // Graceful fallback before migration 001 is applied to an existing DB
    if (err?.code === "42P01") return null;
    throw err;
  }
}

async function saveIdempotencyKey(key, endpoint, requestHash, status, body, traceId) {
  try {
    await pool.query(
      `INSERT INTO idempotency_keys (idempotency_key, endpoint, request_hash, response_status, response_body, trace_id)
       VALUES ($1, $2, $3, $4, $5::jsonb, $6)
       ON CONFLICT (idempotency_key) DO NOTHING`,
      [key, endpoint, requestHash, status, JSON.stringify(body), traceId || null]
    );
  } catch (err) {
    if (err?.code === "42P01") return;
    throw err;
  }
}

const ALLOWED_STAGES = [
  "NEW",
  "APPROVED",
  "MANUAL_REVIEW",
  "DECLINED",
  "CONTACTED",
  "CLOSED",
];

const createLeadSchema = z.object({
  full_name: z.string().min(2).max(120),
  phone: z.string().max(30).optional().default(""),
  email: z.string().email().optional().or(z.literal("")).default(""),
  applicant_address: z.string().max(240).optional().default("Not provided"),
  assigned_agent: z.string().max(80).optional().default("Unassigned"),
  loan_amnt: z.coerce.number().positive().max(50000),
  term: z.enum([" 36 months", " 60 months"]).optional().default(" 36 months"),
  emp_length: z.string().optional().default("5 years"),
  home_ownership: z.enum(["MORTGAGE", "RENT", "OWN"]).optional().default("MORTGAGE"),
  annual_inc: z.coerce.number().positive().max(5000000),
  verification_status: z
    .enum(["Source Verified", "Verified", "Not Verified"])
    .optional()
    .default("Source Verified"),
  purpose: z.string().optional().default("debt_consolidation"),
  addr_state: z.string().length(2).optional().default("CA"),
  dti: z.coerce.number().min(0).max(100),
  delinq_2yrs: z.coerce.number().int().min(0).max(30).optional().default(0),
  fico_score: z.coerce.number().min(300).max(850),
  revol_bal: z.coerce.number().min(0).optional().default(10000),
  revol_util: z.coerce.number().min(0).max(200).optional().default(30),
  total_acc: z.coerce.number().int().min(1).max(200).optional().default(18),
  auto_score: z.boolean().optional().default(true),
});

const updateStageSchema = z.object({
  stage: z.enum(ALLOWED_STAGES),
  assigned_agent: z.string().max(80).optional(),
  actor: z.string().max(80).optional().default("analyst"),
  note: z.string().max(500).optional(),
});

const addNoteSchema = z.object({
  actor: z.string().max(80).optional().default("analyst"),
  message: z.string().min(1).max(1000),
});

const resolveReviewSchema = z.object({
  stage: z.enum(["APPROVED", "DECLINED", "CLOSED"]),
  finding: z.enum(["decision_corrected", "evidence_resolved", "no_material_finding"]),
  note: z.string().trim().min(1).max(500),
  scoring_request: z.string().max(128).nullable(),
});

function decisionToStage(decision = "") {
  const upper = decision.toUpperCase();
  if (upper.startsWith("APPROVED")) return "APPROVED";
  if (upper.startsWith("DECLINED")) return "DECLINED";
  return "MANUAL_REVIEW";
}

async function recordEvent(leadId, eventType, message, actor = "system", metadata = {}, traceId = null) {
  const enrichedMeta = traceId ? { ...metadata, trace_id: traceId } : metadata;
  await pool.query(
    `INSERT INTO lead_events (lead_id, event_type, actor, message, metadata)
     VALUES ($1, $2, $3, $4, $5::jsonb)`,
    [leadId, eventType, actor, message, JSON.stringify(enrichedMeta)]
  );
}

async function scoreLeadById(lead, actor = "ml_engine", traceId = null) {
  const mlResult = await predictCreditRisk(lead, { traceId });
  const championStage = decisionToStage(mlResult.decision);
  const comparison = mlResult.comparison;
  const challengerStage = comparison?.challenger?.stage;
  const disagreement = ["APPROVED", "MANUAL_REVIEW", "DECLINED"].includes(challengerStage)
    && challengerStage !== championStage;
  const nextStage = disagreement ? "MANUAL_REVIEW" : championStage;
  const decision = disagreement ? "MANUAL REVIEW (Model disagreement)" : mlResult.decision;
  const reviewReason = disagreement ? "model_disagreement"
    : nextStage === "MANUAL_REVIEW" ? "underwriting_policy" : null;
  let ecoaNoticeText = null;

  if (nextStage === "DECLINED") {
    try {
      const ecoa = await generateAdverseAction({
        applicant_name: lead.full_name,
        applicant_address: lead.applicant_address || "Not provided",
        fico_score: lead.fico_score,
        reasons: mlResult.risk_factors || [],
        traceId,
      });
      ecoaNoticeText = ecoa.notice_text;
    } catch {
      // Non-fatal: ECOA can be regenerated later from /ecoa
    }
  }

  const updated = await pool.query(
    `WITH scored AS (
     UPDATE loan_leads
     SET predicted_pd = $1,
         risk_grade = $2,
         decision = $3,
         risk_factors = $4::jsonb,
         ml_request_id = $5,
         ml_latency_ms = $6,
         stage = $7,
         ecoa_notice_text = $8,
         scored_at = NOW(),
         updated_at = NOW()
     WHERE id = $9
     AND stage = $10 AND ml_request_id IS NOT DISTINCT FROM $11::text
     RETURNING *
    ), event AS (
      INSERT INTO lead_events (lead_id, event_type, actor, message, metadata)
      SELECT id, 'ML_SCORED', $12, $13, $14::jsonb FROM scored
    )
    SELECT * FROM scored`,
    [
      mlResult.predicted_pd,
      mlResult.risk_grade,
      decision,
      JSON.stringify(mlResult.risk_factors || []),
      mlResult.request_id || null,
      mlResult.latency_ms || null,
      nextStage,
      ecoaNoticeText,
      lead.id,
      lead.stage,
      lead.ml_request_id ?? null,
      actor,
      `Scored ${mlResult.risk_grade} (PD ${(mlResult.predicted_pd * 100).toFixed(1)}%) → ${decision}`,
      JSON.stringify({
        predicted_pd: mlResult.predicted_pd, risk_grade: mlResult.risk_grade,
        latency_ms: mlResult.latency_ms, comparison, review_reason: reviewReason,
        trace_id: traceId,
      }),
    ]
  );

  const scoredLead = updated.rows[0];
  if (!scoredLead) {
    const error = new Error("Lead changed during scoring. Reload it before rescoring.");
    error.statusCode = 409;
    throw error;
  }

  if (nextStage === "DECLINED" && ecoaNoticeText) {
    await recordEvent(lead.id, "ECOA_GENERATED", "Auto-generated CFPB Reg B adverse action notice.", "compliance_bot", {}, traceId);
  }

  // Non-blocking signed webhook dispatch
  dispatchWebhookEvent("lead.scored", {
    lead_id: scoredLead.id,
    full_name: scoredLead.full_name,
    stage: scoredLead.stage,
    risk_grade: scoredLead.risk_grade,
    predicted_pd: Number(scoredLead.predicted_pd),
    decision: scoredLead.decision,
    trace_id: traceId,
  }).catch(() => {});

  if (nextStage === "DECLINED") {
    dispatchWebhookEvent("lead.declined", {
      lead_id: scoredLead.id,
      full_name: scoredLead.full_name,
      risk_grade: scoredLead.risk_grade,
      risk_factors: scoredLead.risk_factors,
      trace_id: traceId,
    }).catch(() => {});
  }

  return scoredLead;
}

// Aggregated pipeline KPIs computed in PostgreSQL
router.get("/stats", async (_req, res, next) => {
  try {
    const [totals, byStage, byGrade] = await Promise.all([
      pool.query(`
        SELECT
          COUNT(*)::int AS total_leads,
          COALESCE(SUM(loan_amnt), 0)::float AS total_requested_volume,
          ROUND(COALESCE(AVG(predicted_pd) * 100, 0), 2)::float AS avg_pd_pct,
          ROUND(COALESCE(AVG(fico_score), 0), 1)::float AS avg_fico
        FROM loan_leads
      `),
      pool.query(`
        SELECT stage, COUNT(*)::int AS count
        FROM loan_leads
        GROUP BY stage
        ORDER BY stage
      `),
      pool.query(`
        SELECT COALESCE(risk_grade, 'Unscored') AS risk_grade, COUNT(*)::int AS count
        FROM loan_leads
        GROUP BY COALESCE(risk_grade, 'Unscored')
        ORDER BY risk_grade
      `),
    ]);

    res.json({
      summary: totals.rows[0],
      by_stage: byStage.rows,
      by_grade: byGrade.rows,
    });
  } catch (err) {
    next(err);
  }
});

// List leads with filters + role-based row scoping & PII masking
router.get("/", requireRole("admin", "risk_manager", "junior_analyst", "auditor"), async (req, res, next) => {
  try {
    const { stage, risk_grade, search, limit = "50", offset = "0" } = req.query;
    const conditions = [];
    const params = [];

    // Mirror Postgres RLS policy in app layer for least-privilege visibility
    if (req.user.role === "junior_analyst") {
      params.push(req.user.agent);
      conditions.push(`assigned_agent = $${params.length}`);
    }

    if (stage && ALLOWED_STAGES.includes(String(stage).toUpperCase())) {
      params.push(String(stage).toUpperCase());
      conditions.push(`stage = $${params.length}`);
    }
    if (risk_grade) {
      params.push(String(risk_grade));
      conditions.push(`risk_grade = $${params.length}`);
    }
    if (search) {
      params.push(`%${String(search).trim()}%`);
      conditions.push(`(full_name ILIKE $${params.length} OR email ILIKE $${params.length} OR phone ILIKE $${params.length})`);
    }

    const where = conditions.length ? `WHERE ${conditions.join(" AND ")}` : "";
    params.push(Math.min(Math.max(Number(limit) || 50, 1), 200));
    params.push(Math.max(Number(offset) || 0, 0));

    const result = await pool.query(
      `SELECT loan_leads.*, CASE WHEN stage = 'MANUAL_REVIEW' THEN (
         SELECT metadata FROM lead_events
         WHERE lead_id = loan_leads.id AND event_type = 'ML_SCORED'
         ORDER BY id DESC LIMIT 1
       ) END AS review_context
       FROM loan_leads ${where}
       ORDER BY ${String(stage).toUpperCase() === "MANUAL_REVIEW"
         ? "COALESCE(scored_at, created_at) ASC, id ASC" : "created_at DESC, id DESC"}
       LIMIT $${params.length - 1} OFFSET $${params.length}`,
      params
    );
    const leads =
      req.user.role === "junior_analyst"
        ? result.rows.map(maskLeadPii)
        : result.rows;
    res.json({
      count: leads.length,
      role_scope: req.user.role,
      leads,
    });
  } catch (err) {
    next(err);
  }
});

// Resolve a specific queue entry and record structured analyst feedback atomically.
router.post("/:id/review", requireRole("admin", "risk_manager"), validateBody(resolveReviewSchema), async (req, res, next) => {
  try {
    const { stage, finding, note, scoring_request } = req.validatedBody;
    const result = await pool.query(
      `WITH reviewed AS (
         UPDATE loan_leads SET stage = $1, ecoa_notice_text = NULL, updated_at = NOW()
         WHERE id = $2 AND stage = 'MANUAL_REVIEW' AND ml_request_id IS NOT DISTINCT FROM $3::text
         RETURNING *
       ), event AS (
         INSERT INTO lead_events (lead_id, event_type, actor, message, metadata)
         SELECT id, 'REVIEW_COMPLETED', $4, $5, $6::jsonb FROM reviewed
       )
       SELECT * FROM reviewed`,
      [stage, req.params.id, scoring_request, req.user.id, note, JSON.stringify({
        from: "MANUAL_REVIEW", to: stage, finding, scoring_request, trace_id: req.traceId,
      })]
    );
    const lead = result.rows[0];
    if (!lead) return res.status(409).json({ error: "Review is no longer current. Refresh the queue." });
    dispatchWebhookEvent("lead.stage_changed", {
      lead_id: lead.id, full_name: lead.full_name, from: "MANUAL_REVIEW", to: stage, actor: req.user.id,
    }).catch(() => {});
    return res.json({ lead });
  } catch (err) {
    return next(err);
  }
});

// Create a new lead & optionally auto-score via Python FastAPI
router.post("/", requireRole("admin", "risk_manager", "junior_analyst"), validateBody(createLeadSchema), async (req, res, next) => {
  try {
    const data = req.validatedBody;
    const idempotencyKey = req.get("idempotency-key")?.trim() || null;
    const requestHash = idempotencyKey ? hashPayload(data) : null;

    if (idempotencyKey) {
      const existing = await lookupIdempotencyKey(idempotencyKey);
      if (existing) {
        if (existing.request_hash !== requestHash) {
          return res.status(409).json({
            error: "Idempotency-Key reused with different request payload",
            trace_id: req.traceId,
          });
        }
        res.setHeader("Idempotency-Replayed", "true");
        return res.status(existing.response_status).json(existing.response_body);
      }
    }

    const insert = await pool.query(
      `INSERT INTO loan_leads (
        full_name, phone, email, applicant_address, assigned_agent,
        loan_amnt, term, emp_length, home_ownership, annual_inc,
        verification_status, purpose, addr_state, dti, delinq_2yrs,
        fico_score, revol_bal, revol_util, total_acc
      ) VALUES (
        $1,$2,$3,$4,$5,
        $6,$7,$8,$9,$10,
        $11,$12,$13,$14,$15,
        $16,$17,$18,$19
      ) RETURNING *`,
      [
        data.full_name,
        data.phone,
        data.email,
        data.applicant_address,
        data.assigned_agent,
        data.loan_amnt,
        data.term,
        data.emp_length,
        data.home_ownership,
        data.annual_inc,
        data.verification_status,
        data.purpose,
        data.addr_state.toUpperCase(),
        data.dti,
        data.delinq_2yrs,
        data.fico_score,
        data.revol_bal,
        data.revol_util,
        data.total_acc,
      ]
    );

    let lead = insert.rows[0];
    await recordEvent(
      lead.id,
      "LEAD_CREATED",
      `New loan application for $${Number(lead.loan_amnt).toLocaleString()} (${lead.purpose})`,
      "crm_intake",
      {},
      req.traceId
    );

    let scoringWarning = null;
    if (data.auto_score) {
      try {
        lead = await scoreLeadById(lead, "xgboost_fastapi", req.traceId);
      } catch (err) {
        scoringWarning = `Lead saved, but ML scoring failed: ${err.message}`;
        await recordEvent(lead.id, "ML_SCORE_FAILED", scoringWarning, "system", {}, req.traceId);
      }
    }

    const responseBody = {
      lead,
      trace_id: req.traceId,
      ...(scoringWarning && { warning: scoringWarning }),
    };

    if (idempotencyKey) {
      await saveIdempotencyKey(idempotencyKey, "POST /api/leads", requestHash, 201, responseBody, req.traceId);
    }

    return res.status(201).json(responseBody);
  } catch (err) {
    next(err);
  }
});

// Get single lead + full audit timeline
router.get("/:id", async (req, res, next) => {
  try {
    const [leadRes, eventsRes] = await Promise.all([
      pool.query(`SELECT * FROM loan_leads WHERE id = $1`, [req.params.id]),
      pool.query(
        `SELECT * FROM lead_events WHERE lead_id = $1 ORDER BY created_at DESC`,
        [req.params.id]
      ),
    ]);

    if (!leadRes.rows.length) {
      return res.status(404).json({ error: "Lead not found" });
    }
    return res.json({ lead: leadRes.rows[0], events: eventsRes.rows });
  } catch (err) {
    return next(err);
  }
});

// Transition CRM stage or reassign agent (restricted to admin / risk_manager)
router.patch("/:id/stage", requireRole("admin", "risk_manager"), validateBody(updateStageSchema), async (req, res, next) => {
  try {
    const { stage, assigned_agent, actor, note } = req.validatedBody;
    const currentRes = await pool.query(`SELECT * FROM loan_leads WHERE id = $1`, [req.params.id]);
    if (!currentRes.rows.length) {
      return res.status(404).json({ error: "Lead not found" });
    }

    const previousStage = currentRes.rows[0].stage;
    const updatedRes = await pool.query(
      `UPDATE loan_leads
       SET stage = $1,
           assigned_agent = COALESCE($2, assigned_agent),
           updated_at = NOW()
       WHERE id = $3
       RETURNING *`,
      [stage, assigned_agent ?? null, req.params.id]
    );

    const msg = note
      ? `Stage changed ${previousStage} → ${stage}: ${note}`
      : `Stage changed ${previousStage} → ${stage}`;
    await recordEvent(req.params.id, "STAGE_CHANGED", msg, req.user?.id || actor, {
      from: previousStage,
      to: stage,
      assigned_agent: updatedRes.rows[0].assigned_agent,
    }, req.traceId);

    dispatchWebhookEvent("lead.stage_changed", {
      lead_id: req.params.id,
      full_name: updatedRes.rows[0].full_name,
      from: previousStage,
      to: stage,
      actor,
    }).catch(() => {});

    return res.json({ lead: updatedRes.rows[0] });
  } catch (err) {
    return next(err);
  }
});

// Add call / follow-up note
router.post("/:id/notes", validateBody(addNoteSchema), async (req, res, next) => {
  try {
    const check = await pool.query(`SELECT id FROM loan_leads WHERE id = $1`, [req.params.id]);
    if (!check.rows.length) {
      return res.status(404).json({ error: "Lead not found" });
    }
    const { actor, message } = req.validatedBody;
    await recordEvent(req.params.id, "NOTE_ADDED", message, actor);
    await pool.query(`UPDATE loan_leads SET updated_at = NOW() WHERE id = $1`, [req.params.id]);
    return res.status(201).json({ status: "recorded" });
  } catch (err) {
    return next(err);
  }
});

// Re-run ML underwriting via FastAPI
router.post("/:id/rescore", async (req, res, next) => {
  try {
    const leadRes = await pool.query(`SELECT * FROM loan_leads WHERE id = $1`, [req.params.id]);
    if (!leadRes.rows.length) {
      return res.status(404).json({ error: "Lead not found" });
    }
    const scored = await scoreLeadById(leadRes.rows[0], "manual_rescore", req.traceId);
    return res.json({ lead: scored });
  } catch (err) {
    return next(err);
  }
});

// Generate / refresh CFPB Reg B ECOA adverse action notice
router.post("/:id/ecoa", async (req, res, next) => {
  try {
    const leadRes = await pool.query(`SELECT * FROM loan_leads WHERE id = $1`, [req.params.id]);
    if (!leadRes.rows.length) {
      return res.status(404).json({ error: "Lead not found" });
    }
    const lead = leadRes.rows[0];
    const ecoa = await generateAdverseAction({
      applicant_name: lead.full_name,
      applicant_address: lead.applicant_address || "Not provided",
      fico_score: lead.fico_score,
      reasons: Array.isArray(lead.risk_factors) ? lead.risk_factors : [],
    });

    await pool.query(
      `UPDATE loan_leads SET ecoa_notice_text = $1, updated_at = NOW() WHERE id = $2`,
      [ecoa.notice_text, lead.id]
    );
    await recordEvent(lead.id, "ECOA_GENERATED", "CFPB Reg B adverse action notice generated.", "analyst");

    return res.json(ecoa);
  } catch (err) {
    return next(err);
  }
});

export default router;
