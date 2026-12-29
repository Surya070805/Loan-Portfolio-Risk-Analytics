import { createHmac } from "node:crypto";
import { isIP } from "node:net";
import { Router } from "express";
import { z } from "zod";
import { config } from "../config.js";
import { pool } from "../db.js";
import { requireRole } from "../middleware/auth.js";
import { validateBody } from "../middleware/validate.js";
import { callGradioEndpoint } from "../services/mlClient.js";

const router = Router();
const channels = ["DIRECT_CUSTOMER", "BROKER_PARTNER"];
const purposes = ["debt_consolidation", "credit_card", "home_improvement", "major_purchase", "small_business"];
const integer = (max) => z.number().int().min(0).max(max);
const featuresSchema = z.object({
  loan_amnt: z.number().min(1000).max(40000),
  term: z.union([z.literal(36), z.literal(60)]),
  purpose: z.enum(purposes),
  annual_inc: z.number().positive().max(100000000),
  emp_length: z.enum(["< 1 year", "1 year", "2 years", "3 years", "4 years", "5 years",
    "6 years", "7 years", "8 years", "9 years", "10+ years", "n/a"]),
  home_ownership: z.enum(["RENT", "MORTGAGE", "OWN"]),
  dti: z.number().min(0).max(100),
  fico_range_low: z.number().int().min(300).max(850),
  delinq_2yrs: integer(100),
  inq_last_6mths: integer(100),
  open_acc: integer(200),
  pub_rec: integer(100),
  revol_bal: z.number().min(0).max(100000000),
  revol_util: z.number().min(0).max(200),
  total_acc: z.number().int().min(1).max(200),
}).strict();

const submitSchema = z.object({
  channel: z.enum(channels),
  broker_id: z.string().trim().regex(/^[A-Za-z0-9_-]{1,80}$/).optional(),
  features: featuresSchema,
  metadata: z.object({
    session_id: z.string().uuid(),
    form_loaded_at: z.string().datetime({ offset: true }),
    time_to_submit_ms: integer(2147483647),
    paste_count: integer(2147483647),
  }).strict(),
}).strict().superRefine((input, ctx) => {
  if ((input.channel === "BROKER_PARTNER") !== Boolean(input.broker_id)) {
    ctx.addIssue({ code: "custom", path: ["broker_id"], message: "Broker ID is required only for broker submissions." });
  }
});

const responseSchema = z.object({
  lr_score: z.number().min(0).max(1),
  xgb_score: z.number().min(0).max(1),
  swap_type: z.string().trim().min(1).max(80),
  routing_decision: z.enum(["AUTO_APPROVE", "AUTO_REJECT", "MANUAL_REVIEW"]),
});
const resolutionSchema = z.object({
  status: z.enum(["APPROVED", "REJECTED"]),
  note: z.string().trim().min(1).max(500),
});
const statusByRoute = { AUTO_APPROVE: "APPROVED", AUTO_REJECT: "REJECTED", MANUAL_REVIEW: "MANUAL_REVIEW" };

const reasons = {
  STAGE0_BLOCKED_VELOCITY: "Too many applications were submitted in a short period. Please wait before trying again.",
  STAGE0_KNOCKOUT: "The application did not meet an initial eligibility requirement.",
  SCORING: "Your application is being evaluated.",
  SCORING_UNAVAILABLE: "Scoring is temporarily unavailable. Your application was saved for tracking.",
  MANUAL_REVIEW: "An underwriter will review your application.",
  APPROVED: "Your application was approved.",
  REJECTED: "Your application was declined.",
};

function policyReason(features) {
  if (features.inq_last_6mths >= 5) return "RECENT_CREDIT_INQUIRIES";
  if (features.dti > 55) return "DEBT_TO_INCOME_LIMIT";
  if (features.loan_amnt > features.annual_inc * 0.8) return "REQUESTED_AMOUNT_TO_INCOME_LIMIT";
  if (features.fico_range_low < 580) return "CREDIT_SCORE_MINIMUM";
  if (features.pub_rec >= 3) return "PUBLIC_RECORDS_LIMIT";
  return null;
}

function keyFor(kind, value) {
  return createHmac("sha256", config.authSecret).update(kind + ":" + value).digest("hex");
}

function addressFor(req) {
  // Use only the platform-supplied Vercel client address on Vercel. A direct
  // Express deployment uses the socket peer and ignores forwarded headers.
  const platformIp = process.env.VERCEL === "1" ? req.get("x-vercel-forwarded-for")?.trim() : "";
  const address = platformIp && isIP(platformIp) ? platformIp : req.socket.remoteAddress;
  return (address || "unknown").replace(/^::ffff:/, "");
}

async function screen(input, req) {
  const { channel, broker_id, features, metadata } = input;
  const ipKey = keyFor("ip", addressFor(req));
  const sessionKey = keyFor("session", metadata.session_id.toLowerCase());
  const connection = await pool.connect();
  try {
    await connection.query("BEGIN");
    // Separate statements give each count a fresh Read Committed snapshot after
    // the concurrent writer commits. Acquire both locks in a consistent order.
    for (const key of [ipKey, sessionKey].sort()) {
      await connection.query("SELECT pg_advisory_xact_lock(hashtextextended($1, 0))", [key]);
    }
    const { rows: [count] } = await connection.query(`
      SELECT count(*) FILTER (WHERE client_ip_key = $1)::int AS ip_count,
             count(*) FILTER (WHERE session_key = $2)::int AS session_count
      FROM intake_applications
      WHERE created_at >= clock_timestamp() - INTERVAL '60 seconds'
        AND (client_ip_key = $1 OR session_key = $2)`, [ipKey, sessionKey]);
    const velocity = count.ip_count >= 5 || count.session_count >= 5
      || (channel === "DIRECT_CUSTOMER" && metadata.time_to_submit_ms < 1200);
    const knockout = velocity ? null : policyReason(features);
    const blocked = velocity || Boolean(knockout);
    const { rows: [row] } = await connection.query(`
      INSERT INTO intake_applications
        (channel, broker_id, features, client_ip_key, session_key, form_loaded_at, time_to_submit_ms,
         paste_count, stage0_status, stage0_reason, final_status)
      VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
      RETURNING id, stage0_status, stage0_reason, final_status, updated_at, reviewed_at`,
    [channel, broker_id ?? null, features, ipKey, sessionKey, metadata.form_loaded_at,
      metadata.time_to_submit_ms, metadata.paste_count, blocked ? "REJECTED" : "PASSED",
      velocity ? "STAGE0_BLOCKED_VELOCITY" : knockout, blocked ? "DECLINED_STAGE_0" : "SCORING"]);
    await connection.query("COMMIT");
    return row;
  } catch (err) {
    await connection.query("ROLLBACK");
    throw err;
  } finally {
    connection.release();
  }
}

function customerStatus(row) {
  let status = row.final_status;
  // A request terminated by the host can leave a pending row. Route it to
  // MANUAL_REVIEW so the applicant workflow never stalls indefinitely.
  if (status === "SCORING" && Date.now() - row.updated_at.getTime() > 70_000) status = "MANUAL_REVIEW";
  const code = status === "DECLINED_STAGE_0"
    ? (row.stage0_reason === "STAGE0_BLOCKED_VELOCITY" ? row.stage0_reason : "STAGE0_KNOCKOUT")
    : status;
  return {
    application_id: row.id,
    status,
    stage0_status: row.stage0_status,
    reason_code: code,
    ...(code === "STAGE0_KNOCKOUT" && { policy_reason: row.stage0_reason }),
    message: reasons[code],
    updated_at: row.updated_at,
  };
}

async function score(input, traceId) {
  const headers = { "Content-Type": "application/json", "X-Request-ID": traceId };
  if (config.hfToken) headers.Authorization = `Bearer ${config.hfToken}`;
  const body = JSON.stringify({ ...input.features, channel: input.channel });
  const signal = AbortSignal.timeout(55_000);
  const response = await fetch(`${config.hfApiUrl}/score`, {
    method: "POST",
    headers,
    body,
    signal,
    redirect: "error",
  });
  // Gradio on a Space can expose the same scorer through its event API.
  if ([404, 405].includes(response.status) && new URL(config.hfApiUrl).hostname.endsWith(".hf.space")) {
    await response.body?.cancel();
    return responseSchema.parse(await callGradioEndpoint("score", [body], traceId, {
      url: config.hfApiUrl, token: config.hfToken, signal,
    }));
  }
  if (!response.ok) throw new Error(`Scorer returned HTTP ${response.status}`);
  return responseSchema.parse(await response.json());
}

router.use((_req, res, next) => {
  res.setHeader("Cache-Control", "no-store");
  next();
});

router.post("/submit", validateBody(submitSchema), async (req, res, next) => {
  try {
    const input = req.validatedBody;
    const row = await screen(input, req);
    if (row.stage0_status === "REJECTED") {
      return res.status(row.stage0_reason === "STAGE0_BLOCKED_VELOCITY" ? 429 : 422).json(customerStatus(row));
    }

    let scores;
    try {
      scores = await score(input, req.traceId);
    } catch (err) {
      req.log?.warn(
        { application_id: row.id, err: err?.message },
        "Stage 1 scorer unavailable — routing application to manual review"
      );
    }
    const status = scores ? statusByRoute[scores.routing_decision] : "MANUAL_REVIEW";
    const swapType = scores ? scores.swap_type : "SCORER_UNAVAILABLE_FALLBACK";
    const routingDecision = scores ? scores.routing_decision : "MANUAL_REVIEW";
    const { rows: [updated] } = await pool.query(`
      UPDATE intake_applications SET final_status = $2, lr_score = $3, xgb_score = $4, swap_type = $5,
        routing_decision = $6, updated_at = clock_timestamp() WHERE id = $1
      RETURNING id, stage0_status, stage0_reason, final_status, updated_at, reviewed_at`,
    [row.id, status, scores?.lr_score ?? null, scores?.xgb_score ?? null, swapType, routingDecision]);
    return res.status(201).json(customerStatus(updated));
  } catch (err) {
    return next(err);
  }
});

const reviewer = requireRole("admin", "risk_manager");
function requireReviewerLogin(req, res, next) {
  if (!process.env.AUTH_SECRET || !req.user?.authenticated
      || typeof req.user.id !== "string" || !req.user.id || req.user.id.startsWith("demo:")) {
    return res.status(401).json({ error: "A reviewer token is required." });
  }
  return next();
}

router.get("/review-queue", requireReviewerLogin, reviewer, async (_req, res, next) => {
  try {
    const { rows } = await pool.query(`
      SELECT id, channel, broker_id, features, lr_score, xgb_score, swap_type, created_at
      FROM intake_applications WHERE final_status = 'MANUAL_REVIEW'
      ORDER BY created_at, id LIMIT 100`);
    return res.json({ applications: rows });
  } catch (err) {
    return next(err);
  }
});

router.param("id", (req, res, next, id) => {
  if (!z.string().uuid().safeParse(id).success) return res.status(404).json({ error: "Application not found." });
  return next();
});

router.post("/:id/review", requireReviewerLogin, reviewer, validateBody(resolutionSchema), async (req, res, next) => {
  try {
    const { status, note } = req.validatedBody;
    const { rows: [row] } = await pool.query(`
      UPDATE intake_applications SET final_status = $2, reviewer_id = $3, reviewer_note = $4,
        reviewed_at = clock_timestamp(), updated_at = clock_timestamp()
      WHERE id = $1 AND final_status = 'MANUAL_REVIEW'
      RETURNING id, stage0_status, stage0_reason, final_status, updated_at, reviewed_at`,
    [req.params.id, status, req.user.id, note]);
    if (!row) return res.status(409).json({ error: "This application is no longer awaiting review." });
    return res.json(customerStatus(row));
  } catch (err) {
    return next(err);
  }
});

router.get("/:id", async (req, res, next) => {
  try {
    const { rows: [row] } = await pool.query(`
      SELECT id, stage0_status, stage0_reason, final_status, updated_at, reviewed_at
      FROM intake_applications WHERE id = $1`, [req.params.id]);
    if (!row) return res.status(404).json({ error: "Application not found." });
    return res.json(customerStatus(row));
  } catch (err) {
    return next(err);
  }
});

export default router;
