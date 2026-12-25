import crypto from "node:crypto";
import { config } from "../config.js";
import { pool } from "../db.js";

export const DEFAULT_MAX_ATTEMPTS = 3;

export function signPayload(rawBody, secret = config.webhookSecret) {
  const hmac = crypto.createHmac("sha256", secret).update(rawBody).digest("hex");
  return `sha256=${hmac}`;
}

/**
 * Exponential backoff delay (ms): 1s -> 4s -> 16s (base * 4^(attempt-1)).
 */
export function computeBackoffMs(attempt, baseMs = 1000) {
  const safeAttempt = Math.max(1, Number(attempt) || 1);
  return baseMs * 4 ** (safeAttempt - 1);
}

/**
 * Delivers a signed webhook payload with exponential backoff retries.
 * Injectable fetchFn/sleepFn allow fast deterministic unit tests.
 */
export async function deliverWithRetry({
  targetUrl,
  eventType,
  rawBody,
  signature,
  maxAttempts = DEFAULT_MAX_ATTEMPTS,
  baseBackoffMs = 1000,
  timeoutMs = 5000,
  fetchFn = fetch,
  sleepFn = (ms) => new Promise((r) => setTimeout(r, ms)),
  traceId = null,
}) {
  let attempt = 0;
  let statusCode = null;
  let success = false;
  let errorMessage = null;
  let totalLatencyMs = 0;

  while (attempt < maxAttempts) {
    attempt += 1;
    const start = performance.now();
    try {
      const headers = {
        "Content-Type": "application/json",
        "X-Event-Type": eventType,
        "X-Signature-256": signature,
        "X-Webhook-Attempt": String(attempt),
      };
      if (traceId) headers["X-Request-ID"] = traceId;

      const res = await fetchFn(targetUrl, {
        method: "POST",
        headers,
        body: rawBody,
        signal: AbortSignal.timeout(timeoutMs),
      });
      statusCode = res.status;
      success = res.ok;
      if (res.ok) {
        errorMessage = null;
        totalLatencyMs += performance.now() - start;
        break;
      }
      errorMessage = `HTTP ${res.status}`;
      // Do not retry permanent 4xx errors (except 408 timeout / 429 rate-limit)
      if (res.status >= 400 && res.status < 500 && res.status !== 408 && res.status !== 429) {
        totalLatencyMs += performance.now() - start;
        break;
      }
    } catch (err) {
      statusCode = null;
      success = false;
      errorMessage = err.message || "Network error";
    }
    totalLatencyMs += performance.now() - start;

    if (attempt < maxAttempts) {
      await sleepFn(computeBackoffMs(attempt, baseBackoffMs));
    }
  }

  return {
    attemptCount: attempt,
    maxAttempts,
    statusCode,
    success,
    deadLettered: !success,
    errorMessage,
    latencyMs: Number(totalLatencyMs.toFixed(2)),
  };
}

/**
 * Dispatches an event to all active PostgreSQL-registered webhooks subscribed to `eventType`.
 * Signs every payload with HMAC-SHA256 (`X-Signature-256`), retries transient failures,
 * and records final outcome / dead-letter state in `webhook_deliveries`.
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

  const traceId = data?.trace_id || null;
  const envelope = {
    event: eventType,
    timestamp: new Date().toISOString(),
    trace_id: traceId,
    data,
  };
  const rawBody = JSON.stringify(envelope);
  const signature = signPayload(rawBody);

  const deliveries = await Promise.allSettled(
    hooks.map(async (hook) => {
      const outcome = await deliverWithRetry({
        targetUrl: hook.target_url,
        eventType,
        rawBody,
        signature,
        traceId,
      });

      try {
        await dbPool.query(
          `INSERT INTO webhook_deliveries
            (webhook_id, event_type, payload, status_code, success, error_message,
             latency_ms, trace_id, attempt_count, max_attempts, dead_lettered)
           VALUES ($1, $2, $3::jsonb, $4, $5, $6, $7, $8, $9, $10, $11)`,
          [
            hook.id,
            eventType,
            rawBody,
            outcome.statusCode,
            outcome.success,
            outcome.errorMessage,
            outcome.latencyMs,
            traceId,
            outcome.attemptCount,
            outcome.maxAttempts,
            outcome.deadLettered,
          ]
        );
      } catch (err) {
        // Fallback if migrations 001/002 are not yet applied to an existing live DB
        if (err?.code === "42703") {
          await dbPool.query(
            `INSERT INTO webhook_deliveries
              (webhook_id, event_type, payload, status_code, success, error_message, latency_ms)
             VALUES ($1, $2, $3::jsonb, $4, $5, $6, $7)`,
            [
              hook.id,
              eventType,
              rawBody,
              outcome.statusCode,
              outcome.success,
              outcome.errorMessage,
              outcome.latencyMs,
            ]
          );
        } else {
          throw err;
        }
      }

      return { webhook_id: hook.id, ...outcome };
    })
  );

  return deliveries.map((d) => (d.status === "fulfilled" ? d.value : { success: false }));
}
