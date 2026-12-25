import crypto from "node:crypto";

const SAFE_TRACE_ID_RE = /^[A-Za-z0-9._:-]{1,128}$/;

/**
 * Generates or propagates a sanitized X-Request-ID across Node.js logs,
 * PostgreSQL audit rows, webhooks, and downstream Python ML/RAG calls.
 */
export function requestIdMiddleware(req, res, next) {
  const incoming = req.get("x-request-id");
  const traceId =
    incoming && SAFE_TRACE_ID_RE.test(incoming.trim())
      ? incoming.trim()
      : crypto.randomUUID();

  req.id = traceId;
  req.traceId = traceId;
  res.setHeader("X-Request-ID", traceId);
  next();
}
