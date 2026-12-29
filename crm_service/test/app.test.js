import test from "node:test";
import assert from "node:assert/strict";
import crypto from "node:crypto";
import { createApp } from "../src/app.js";
import { signPayload, computeBackoffMs, deliverWithRetry } from "../src/services/webhookService.js";
import { CircuitBreaker } from "../src/services/circuitBreaker.js";
import { issueToken, verifyToken, maskLeadPii } from "../src/middleware/auth.js";
import { hashPassword, verifyPassword } from "../src/utils/password.js";
import { derivePrincipalReasons, buildAdverseActionNotice } from "../src/routes/applications.js";
import { isPrivateOrReservedIp, validateWebhookUrl } from "../src/utils/urlGuard.js";

test("HMAC-SHA256 webhook signature matches expected digest", () => {
  const body = JSON.stringify({ event: "lead.scored", data: { id: "123" } });
  const secret = "test-secret";
  const expected =
    "sha256=" + crypto.createHmac("sha256", secret).update(body).digest("hex");
  assert.equal(signPayload(body, secret), expected);
});

test("POST /api/leads rejects invalid payloads via Zod validation", async () => {
  const app = createApp({ enableLogging: false });
  const server = app.listen(0);
  try {
    const { port } = server.address();
    const res = await fetch(`http://127.0.0.1:${port}/api/leads`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ full_name: "A", loan_amnt: -500, fico_score: 999 }),
    });
    assert.equal(res.status, 400);
    const json = await res.json();
    assert.equal(json.error, "Validation failed");
    assert.ok(Array.isArray(json.details) && json.details.length >= 2);
  } finally {
    server.close();
  }
});

test("Unknown route returns 404 JSON error", async () => {
  const app = createApp({ enableLogging: false });
  const server = app.listen(0);
  try {
    const { port } = server.address();
    const res = await fetch(`http://127.0.0.1:${port}/api/does-not-exist`);
    assert.equal(res.status, 404);
    const json = await res.json();
    assert.match(json.error, /Route not found/);
  } finally {
    server.close();
  }
});

test("GET / serves interactive CRM console HTML", async () => {
  const app = createApp({ enableLogging: false });
  const server = app.listen(0);
  try {
    const { port } = server.address();
    const res = await fetch(`http://127.0.0.1:${port}/`);
    assert.equal(res.status, 200);
    const html = await res.text();
    assert.match(html, /LendingClub Underwriting CRM/);
  } finally {
    server.close();
  }
});

test("X-Request-ID is generated when omitted and echoed when provided", async () => {
  const app = createApp({ enableLogging: false });
  const server = app.listen(0);
  try {
    const { port } = server.address();
    const r1 = await fetch(`http://127.0.0.1:${port}/api/does-not-exist`);
    const generated = r1.headers.get("x-request-id");
    assert.ok(generated && generated.length >= 16);

    const customTrace = "trace-test-12345";
    const r2 = await fetch(`http://127.0.0.1:${port}/api/does-not-exist`, {
      headers: { "X-Request-ID": customTrace },
    });
    assert.equal(r2.headers.get("x-request-id"), customTrace);
  } finally {
    server.close();
  }
});

test("SSRF urlGuard blocks loopback, private, metadata, credentialed, and non-HTTPS URLs", async () => {
  assert.equal(isPrivateOrReservedIp("127.0.0.1"), true);
  assert.equal(isPrivateOrReservedIp("169.254.169.254"), true);
  assert.equal(isPrivateOrReservedIp("10.0.0.5"), true);
  assert.equal(isPrivateOrReservedIp("192.168.1.10"), true);
  assert.equal(isPrivateOrReservedIp("::1"), true);
  assert.equal(isPrivateOrReservedIp("8.8.8.8"), false);

  const blocked = [
    "http://169.254.169.254/latest/meta-data",
    "https://localhost/hook",
    "https://127.0.0.1/hook",
    "https://10.1.2.3/hook",
    "http://example.com/hook",
    "https://user:pass@example.com/hook",
    "file:///etc/passwd",
  ];
  for (const url of blocked) {
    const res = await validateWebhookUrl(url, { allowHttp: false, resolveDns: false });
    assert.equal(res.ok, false, `Expected SSRF guard to block ${url}`);
  }

  const allowed = await validateWebhookUrl("https://hooks.example.com/events", {
    allowHttp: false,
    resolveDns: false,
  });
  assert.equal(allowed.ok, true);
});

test("POST /api/webhooks blocks SSRF target_url with HTTP 400", async () => {
  const app = createApp({ enableLogging: false });
  const server = app.listen(0);
  try {
    const { port } = server.address();
    const res = await fetch(`http://127.0.0.1:${port}/api/webhooks`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: "Evil Metadata Hook",
        target_url: "http://169.254.169.254/latest/meta-data",
      }),
    });
    assert.equal(res.status, 400);
    const json = await res.json();
    assert.equal(json.error, "Blocked webhook URL");
    assert.ok(json.trace_id);
  } finally {
    server.close();
  }
});

test("deliverWithRetry retries transient 5xx with exponential backoff and succeeds", async () => {
  assert.deepEqual([computeBackoffMs(1), computeBackoffMs(2), computeBackoffMs(3)], [1000, 4000, 16000]);

  const sleeps = [];
  let calls = 0;
  const result = await deliverWithRetry({
    targetUrl: "https://hooks.example.com/events",
    eventType: "lead.scored",
    rawBody: "{}",
    signature: "sha256=test",
    maxAttempts: 3,
    baseBackoffMs: 100,
    fetchFn: async () => {
      calls += 1;
      return { ok: calls === 3, status: calls === 3 ? 200 : 503 };
    },
    sleepFn: async (ms) => {
      sleeps.push(ms);
    },
  });

  assert.equal(result.success, true);
  assert.equal(result.attemptCount, 3);
  assert.equal(result.deadLettered, false);
  assert.deepEqual(sleeps, [100, 400]);
});

test("deliverWithRetry marks exhausted failures as dead-lettered and skips retrying 400", async () => {
  const resExhausted = await deliverWithRetry({
    targetUrl: "https://hooks.example.com/events",
    eventType: "lead.declined",
    rawBody: "{}",
    signature: "sha256=test",
    maxAttempts: 3,
    fetchFn: async () => ({ ok: false, status: 500 }),
    sleepFn: async () => {},
  });
  assert.equal(resExhausted.success, false);
  assert.equal(resExhausted.deadLettered, true);
  assert.equal(resExhausted.attemptCount, 3);

  const resBadReq = await deliverWithRetry({
    targetUrl: "https://hooks.example.com/events",
    eventType: "lead.declined",
    rawBody: "{}",
    signature: "sha256=test",
    maxAttempts: 3,
    fetchFn: async () => ({ ok: false, status: 400 }),
    sleepFn: async () => {},
  });
  assert.equal(resBadReq.deadLettered, true);
  assert.equal(resBadReq.attemptCount, 1);
});

test("CircuitBreaker opens after threshold, fails fast, and closes on recovery probe", async () => {
  let fakeNow = 1000;
  const cb = new CircuitBreaker({ name: "ml", failureThreshold: 2, cooldownMs: 5000, nowFn: () => fakeNow });

  await assert.rejects(() => cb.execute(async () => { throw new Error("boom"); }));
  assert.equal(cb.snapshot().state, "CLOSED");

  await assert.rejects(() => cb.execute(async () => { throw new Error("boom"); }));
  assert.equal(cb.snapshot().state, "OPEN");

  await assert.rejects(
    () => cb.execute(async () => "should not run"),
    (err) => err.code === "CIRCUIT_OPEN" && err.statusCode === 503
  );

  fakeNow += 5001;
  const ok = await cb.execute(async () => "recovered");
  assert.equal(ok, "recovered");
  assert.equal(cb.snapshot().state, "CLOSED");
});

test("Auth tokens sign/verify cleanly, reject tampering, and mask analyst PII", () => {
  const token = issueToken({ sub: "user-42", role: "junior_analyst", agent: "Asha K" });
  const claims = verifyToken(token);
  assert.equal(claims.sub, "user-42");
  assert.equal(claims.role, "junior_analyst");
  assert.equal(verifyToken(token.slice(0, -3) + "xxx"), null);

  const expired = issueToken({ sub: "user-42", role: "auditor" }, { ttlSeconds: -10 });
  assert.equal(verifyToken(expired), null);

  const masked = maskLeadPii({
    full_name: "Alex Taylor",
    email: "alex.taylor@example.com",
    phone: "+1 (415) 555-0199",
    applicant_address: "123 Market St",
  });
  assert.equal(masked.email, "a***@example.com");
  assert.equal(masked.phone, "****-0199");
  assert.match(masked.applicant_address, /REDACTED/);
  assert.equal(masked.pii_masked, true);
});

test("RBAC blocks auditor from mutating leads/webhooks with HTTP 403", async () => {
  const app = createApp({ enableLogging: false });
  const server = app.listen(0);
  try {
    const { port } = server.address();
    const auditorToken = issueToken({ sub: "auditor-1", role: "auditor" });

    const rLead = await fetch(`http://127.0.0.1:${port}/api/leads`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${auditorToken}`,
      },
      body: JSON.stringify({ full_name: "Blocked Write", loan_amnt: 10000, annual_inc: 80000, dti: 15, fico_score: 720 }),
    });
    assert.equal(rLead.status, 403);

    const rHook = await fetch(`http://127.0.0.1:${port}/api/webhooks`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Demo-Role": "junior_analyst",
      },
      body: JSON.stringify({ name: "Unauthorized Hook", target_url: "https://hooks.example.com/ok" }),
    });
    assert.equal(rHook.status, 403);
  } finally {
    server.close();
  }
});

test("scrypt password hashing uses unique salts and verifies in constant time", async () => {
  const h1 = await hashPassword("Str0ng!Pass123");
  const h2 = await hashPassword("Str0ng!Pass123");
  assert.ok(h1.startsWith("scrypt$"));
  assert.notEqual(h1, h2, "Expected unique random salt per hash");
  assert.equal(await verifyPassword("Str0ng!Pass123", h1), true);
  assert.equal(await verifyPassword("WrongPassword!", h1), false);
  assert.equal(await verifyPassword("Str0ng!Pass123", "plaintext"), false);
  await assert.rejects(() => hashPassword("short"));
});

test("Strict CSP, HSTS, nosniff, and CORS allowlist headers are enforced", async () => {
  const app = createApp({ enableLogging: false });
  const server = app.listen(0);
  try {
    const { port } = server.address();
    const resAllowed = await fetch(`http://127.0.0.1:${port}/api/auth/whoami`, {
      headers: { Origin: "https://loan-portfolio-risk-analytics.vercel.app" },
    });
    const csp = resAllowed.headers.get("content-security-policy") || "";
    assert.match(csp, /script-src 'self'/);
    assert.match(csp, /object-src 'none'/);
    assert.match(csp, /frame-ancestors 'none'/);
    assert.equal(resAllowed.headers.get("x-content-type-options"), "nosniff");
    assert.ok(resAllowed.headers.get("strict-transport-security"));
    assert.equal(
      resAllowed.headers.get("access-control-allow-origin"),
      "https://loan-portfolio-risk-analytics.vercel.app"
    );

    const resBlocked = await fetch(`http://127.0.0.1:${port}/api/auth/whoami`, {
      headers: { Origin: "https://evil.example.com" },
    });
    assert.equal(resBlocked.headers.get("access-control-allow-origin"), null);
  } finally {
    server.close();
  }
});

test("POST /api/auth/register blocks admin self-escalation and short passwords", async () => {
  const app = createApp({ enableLogging: false });
  const server = app.listen(0);
  try {
    const { port } = server.address();
    const rAdmin = await fetch(`http://127.0.0.1:${port}/api/auth/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        full_name: "Mallory Test",
        email: "mallory@example.com",
        password: "Str0ng!Pass123",
        role: "admin",
      }),
    });
    assert.equal(rAdmin.status, 400);

    const rShort = await fetch(`http://127.0.0.1:${port}/api/auth/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        full_name: "Bob Test",
        email: "bob@example.com",
        password: "123",
        role: "applicant",
      }),
    });
    assert.equal(rShort.status, 400);
  } finally {
    server.close();
  }
});

test("Adverse action reasons & CFPB Form C-1 notice are generated deterministically", () => {
  const reasons = derivePrincipalReasons(
    { fico_range_low: 590, dti: 42.5, delinq_2yrs: 2, revol_util: 88, inq_last_6mths: 4, loan_amnt: 20000, annual_inc: 40000 },
    { lrScore: 0.42, xgbScore: 0.39 }
  );
  assert.ok(reasons.length >= 3 && reasons.length <= 4);
  assert.match(reasons[0], /Credit score/);

  const notice = buildAdverseActionNotice({
    applicationId: "28825cef-9d63-49c9-be6d-c469564b2c81",
    principalReasons: reasons,
    ficoScore: 590,
    noticeDate: "2026-12-29",
  });
  assert.match(notice, /Model Form C-1/);
  assert.match(notice, /28825cef-9d63-49c9-be6d-c469564b2c81/);
  assert.match(notice, /Consumer Financial Protection Bureau/);
  assert.match(notice, /self-reported/i);
});
