import crypto from "node:crypto";
import { config } from "../config.js";
import { pool } from "../db.js";

export function signPayload(rawBody, secret = config.webhookSecret) {
  const hmac = crypto.createHmac("sha256", secret).update(rawBody).digest("hex");
  return `sha256=${hmac}`;
}

/**
 * Dispatches an event to all active PostgreSQL-registered webhooks subscribed to `eventType`.
 * Signs every payload with HMAC-SHA256 (`X-Signature-256`) and records delivery outcome.
 */
export async function dispatchWebhookEvent(eventType, data, dbPool = pool) {
  let hooks;
  try {
    const result = await dbPool.query(
      `SELECT id, name, target_url FROM webhooks
       WHERE is_active = TRUE AND $1 = ANY(events)`,
      [eventType]
    );
    hooks = result.rows;
  } catch {
    return [];
  }

  if (!hooks.length) return [];

  const envelope = {
    event: eventType,
    timestamp: new Date().toISOString(),
    data,
  };
  const rawBody = JSON.stringify(envelope);
  const signature = signPayload(rawBody);

  const deliveries = await Promise.allSettled(
    hooks.map(async (hook) => {
      const start = performance.now();
      let statusCode = null;
      let success = false;
      let errorMessage = null;

      try {
        const res = await fetch(hook.target_url, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-Event-Type": eventType,
            "X-Signature-256": signature,
          },
          body: rawBody,
          signal: AbortSignal.timeout(5000),
        });
        statusCode = res.status;
        success = res.ok;
        if (!res.ok) errorMessage = `HTTP ${res.status}`;
      } catch (err) {
        errorMessage = err.message;
      }

      const latencyMs = Number((performance.now() - start).toFixed(2));
      await dbPool.query(
        `INSERT INTO webhook_deliveries
          (webhook_id, event_type, payload, status_code, success, error_message, latency_ms)
         VALUES ($1, $2, $3::jsonb, $4, $5, $6, $7)`,
        [hook.id, eventType, rawBody, statusCode, success, errorMessage, latencyMs]
      );
      return { webhook_id: hook.id, statusCode, success, latencyMs };
    })
  );

  return deliveries.map((d) => (d.status === "fulfilled" ? d.value : { success: false }));
}
