import test from "node:test";
import assert from "node:assert/strict";
import crypto from "node:crypto";
import { createApp } from "../src/app.js";
import { signPayload } from "../src/services/webhookService.js";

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
