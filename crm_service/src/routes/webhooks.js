import { Router } from "express";
import { z } from "zod";
import { pool } from "../db.js";
import { config } from "../config.js";
import { validateBody } from "../middleware/validate.js";
import { requireRole } from "../middleware/auth.js";
import { validateWebhookUrl } from "../utils/urlGuard.js";
import { deliverWithRetry, signPayload } from "../services/webhookService.js";

const router = Router();

const createWebhookSchema = z.object({
  name: z.string().min(2).max(100),
  target_url: z.string().url(),
  events: z
    .array(z.enum(["lead.scored", "lead.declined", "lead.stage_changed"]))
    .min(1)
    .optional()
    .default(["lead.scored", "lead.declined", "lead.stage_changed"]),
});

router.get("/", async (_req, res, next) => {
  try {
    const result = await pool.query(`SELECT * FROM webhooks ORDER BY created_at DESC`);
    res.json({ count: result.rows.length, webhooks: result.rows });
  } catch (err) {
    next(err);
  }
});

router.post("/", requireRole("admin", "risk_manager"), validateBody(createWebhookSchema), async (req, res, next) => {
  try {
    const { name, target_url, events } = req.validatedBody;
    const urlCheck = await validateWebhookUrl(target_url, {
      allowHttp: config.allowHttpWebhooks,
    });
    if (!urlCheck.ok) {
      return res.status(400).json({
        error: "Blocked webhook URL",
        detail: urlCheck.reason,
        trace_id: req.traceId,
      });
    }

    const result = await pool.query(
      `INSERT INTO webhooks (name, target_url, events)
       VALUES ($1, $2, $3)
       RETURNING *`,
      [name, urlCheck.normalizedUrl, events]
    );
    return res.status(201).json({ webhook: result.rows[0], trace_id: req.traceId });
  } catch (err) {
    return next(err);
  }
});

router.delete("/:id", requireRole("admin", "risk_manager"), async (req, res, next) => {
  try {
    const result = await pool.query(
      `DELETE FROM webhooks WHERE id = $1 RETURNING id`,
      [req.params.id]
    );
    if (!result.rows.length) {
      return res.status(404).json({ error: "Webhook not found" });
    }
    return res.json({ deleted: result.rows[0].id });
  } catch (err) {
    return next(err);
  }
});

router.get("/deliveries", async (_req, res, next) => {
  try {
    const result = await pool.query(
      `SELECT d.id, w.name AS webhook_name, d.event_type, d.status_code, d.success, d.error_message, d.latency_ms, d.delivered_at
       FROM webhook_deliveries d
       JOIN webhooks w ON w.id = d.webhook_id
       ORDER BY d.delivered_at DESC
       LIMIT 50`
    );
    res.json({ count: result.rows.length, deliveries: result.rows });
  } catch (err) {
    next(err);
  }
});

// Dead-letter queue (DLQ): failed deliveries exhausted after retries
router.get("/dlq", async (_req, res, next) => {
  try {
    const result = await pool.query(
      `SELECT d.id, d.webhook_id, w.name AS webhook_name, w.target_url, d.event_type,
              d.status_code, d.error_message, d.attempt_count, d.max_attempts,
              d.dead_lettered, d.trace_id, d.delivered_at, d.replayed_at
       FROM webhook_deliveries d
       JOIN webhooks w ON w.id = d.webhook_id
       WHERE d.success = FALSE
       ORDER BY d.delivered_at DESC
       LIMIT 50`
    );
    res.json({ count: result.rows.length, dead_letters: result.rows });
  } catch (err) {
    next(err);
  }
});

// Manual replay of a failed / dead-lettered webhook delivery
router.post("/dlq/:id/replay", requireRole("admin", "risk_manager"), async (req, res, next) => {
  try {
    const lookup = await pool.query(
      `SELECT d.id, d.webhook_id, d.event_type, d.payload, d.trace_id, w.target_url
       FROM webhook_deliveries d
       JOIN webhooks w ON w.id = d.webhook_id
       WHERE d.id = $1`,
      [req.params.id]
    );
    if (!lookup.rows.length) {
      return res.status(404).json({ error: "Delivery not found" });
    }
    const row = lookup.rows[0];
    const urlCheck = await validateWebhookUrl(row.target_url, {
      allowHttp: config.allowHttpWebhooks,
    });
    if (!urlCheck.ok) {
      return res.status(400).json({ error: "Blocked webhook URL", detail: urlCheck.reason });
    }

    const rawBody = JSON.stringify(row.payload);
    const outcome = await deliverWithRetry({
      targetUrl: urlCheck.normalizedUrl,
      eventType: row.event_type,
      rawBody,
      signature: signPayload(rawBody),
      traceId: req.traceId || row.trace_id,
    });

    await pool.query(
      `UPDATE webhook_deliveries
       SET status_code = $1,
           success = $2,
           error_message = $3,
           latency_ms = $4,
           attempt_count = attempt_count + $5,
           dead_lettered = $6,
           replayed_at = NOW()
       WHERE id = $7`,
      [
        outcome.statusCode,
        outcome.success,
        outcome.errorMessage,
        outcome.latencyMs,
        outcome.attemptCount,
        outcome.deadLettered,
        row.id,
      ]
    );

    return res.json({ replayed_id: row.id, trace_id: req.traceId, ...outcome });
  } catch (err) {
    return next(err);
  }
});

export default router;
