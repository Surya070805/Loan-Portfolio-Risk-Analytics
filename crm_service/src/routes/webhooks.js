import { Router } from "express";
import { z } from "zod";
import { pool } from "../db.js";
import { validateBody } from "../middleware/validate.js";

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

router.post("/", validateBody(createWebhookSchema), async (req, res, next) => {
  try {
    const { name, target_url, events } = req.validatedBody;
    const result = await pool.query(
      `INSERT INTO webhooks (name, target_url, events)
       VALUES ($1, $2, $3)
       RETURNING *`,
      [name, target_url, events]
    );
    res.status(201).json({ webhook: result.rows[0] });
  } catch (err) {
    next(err);
  }
});

router.delete("/:id", async (req, res, next) => {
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

export default router;
