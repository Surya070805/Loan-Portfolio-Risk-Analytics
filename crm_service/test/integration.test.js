import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createApp } from "../src/app.js";
import { pool } from "../src/db.js";
import { runMigrations } from "../src/db/migrate.js";
import { issueToken } from "../src/middleware/auth.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ENABLE_PG = process.env.PG_INTEGRATION === "1";

test(
  "PostgreSQL migrations, idempotency, RBAC/PII masking, and triage SQL pack",
  { skip: !ENABLE_PG && "Set PG_INTEGRATION=1 with a running Postgres instance" },
  async () => {
    // 1. Migrations apply cleanly AND second run is a zero-op (idempotent)
    const firstRun = await runMigrations();
    assert.ok(firstRun.applied.length >= 3, "Expected migrations 001-003 to apply");
    const secondRun = await runMigrations();
    assert.equal(secondRun.applied.length, 0, "Expected second migration run to be idempotent");

    const app = createApp({ enableLogging: false });
    const server = app.listen(0);
    const { port } = server.address();
    const base = `http://127.0.0.1:${port}`;

    try {
      const managerToken = issueToken({ sub: "mgr-1", role: "risk_manager", agent: "Manager A" });
      const analystToken = issueToken({ sub: "an-1", role: "junior_analyst", agent: "Asha K" });
      const auditorToken = issueToken({ sub: "aud-1", role: "auditor", agent: "Audit Team" });

      const leadPayload = {
        full_name: "Integration Test Borrower",
        email: "borrower@example.com",
        phone: "415-555-0199",
        applicant_address: "100 Main St, SF, CA",
        assigned_agent: "Asha K",
        loan_amnt: 12000,
        annual_inc: 95000,
        dti: 14.2,
        fico_score: 740,
        auto_score: false,
      };

      // 2. Idempotency-Key creates once, replays cleanly, rejects payload mismatch (409)
      const idemKey = `it-${Date.now()}`;
      const r1 = await fetch(`${base}/api/leads`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${managerToken}`,
          "Idempotency-Key": idemKey,
          "X-Request-ID": "trace-it-001",
        },
        body: JSON.stringify(leadPayload),
      });
      assert.equal(r1.status, 201);
      const b1 = await r1.json();
      assert.equal(b1.trace_id, "trace-it-001");

      const r2 = await fetch(`${base}/api/leads`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${managerToken}`,
          "Idempotency-Key": idemKey,
        },
        body: JSON.stringify(leadPayload),
      });
      assert.equal(r2.status, 201);
      assert.equal(r2.headers.get("idempotency-replayed"), "true");
      const b2 = await r2.json();
      assert.equal(b2.lead.id, b1.lead.id);

      const rConflict = await fetch(`${base}/api/leads`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${managerToken}`,
          "Idempotency-Key": idemKey,
        },
        body: JSON.stringify({ ...leadPayload, loan_amnt: 25000 }),
      });
      assert.equal(rConflict.status, 409);

      // 3. Analyst gets ONLY assigned leads with masked PII
      const rAnalyst = await fetch(`${base}/api/leads`, {
        headers: { Authorization: `Bearer ${analystToken}` },
      });
      assert.equal(rAnalyst.status, 200);
      const analystJson = await rAnalyst.json();
      assert.ok(analystJson.leads.length >= 1);
      const seen = analystJson.leads.find((l) => l.id === b1.lead.id);
      assert.ok(seen);
      assert.equal(seen.email, "b***@example.com");
      assert.equal(seen.phone, "****-0199");
      assert.equal(seen.pii_masked, true);

      // 4. Auditor is strictly read-only (403 on mutations)
      const rAudWrite = await fetch(`${base}/api/leads/${b1.lead.id}/stage`, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${auditorToken}`,
        },
        body: JSON.stringify({ stage: "APPROVED" }),
      });
      assert.equal(rAudWrite.status, 403);

      // Exercise the score, queue, and resolution paths with controlled model decisions.
      const originalFetch = globalThis.fetch;
      const fakeScorer = test.mock.method(globalThis, "fetch", (url, options) => {
        if (!String(url).endsWith("/predict")) return originalFetch(url, options);
        return Promise.resolve(Response.json({
          request_id: "review-test-score",
          decision: "APPROVED (Prime Auto-Approval)",
          predicted_pd: 0.08,
          risk_grade: "Grade A",
          comparison: {
            policy_version: "underwriting-v1",
            champion: { version: "xgboost_v1", stage: "APPROVED", score: 0.08 },
            challenger: { version: "review_logistic_v1", stage: "DECLINED", score: 0.40 },
          },
        }));
      });
      try {
        const leadUrl = `${base}/api/leads/${b1.lead.id}`;
        const jsonHeaders = { Authorization: `Bearer ${managerToken}`, "Content-Type": "application/json" };
        const scoreResponse = await fetch(`${leadUrl}/rescore`, { method: "POST", headers: jsonHeaders });
        assert.equal(scoreResponse.status, 200);
        assert.equal((await scoreResponse.json()).lead.stage, "MANUAL_REVIEW");
        const queueResponse = await fetch(`${base}/api/leads?stage=MANUAL_REVIEW`, { headers: jsonHeaders });
        const entry = (await queueResponse.json()).leads.find((item) => item.id === b1.lead.id);
        assert.equal(entry.review_context.review_reason, "model_disagreement");
        assert.equal(entry.review_context.comparison.challenger.stage, "DECLINED");

        const resolve = (scoring_request) => fetch(`${leadUrl}/review`, {
          method: "POST", headers: jsonHeaders, body: JSON.stringify({
            stage: "APPROVED", finding: "evidence_resolved", note: "Verified income", scoring_request,
          }),
        });
        assert.equal((await resolve("stale-score")).status, 409);
        assert.equal((await resolve(entry.ml_request_id)).status, 200);
        assert.equal((await resolve(entry.ml_request_id)).status, 409);
        const timeline = await (await fetch(leadUrl, { headers: jsonHeaders })).json();
        const review = timeline.events.find((event) => event.event_type === "REVIEW_COMPLETED");
        assert.equal(review.metadata.finding, "evidence_resolved");
        assert.equal(review.actor, "mgr-1");
      } finally {
        fakeScorer.mock.restore();
      }

      // 5. All 8 queries in sql/postgres_incident_triage.sql execute cleanly on real Postgres
      const triagePath = path.join(__dirname, "..", "..", "sql", "postgres_incident_triage.sql");
      const triageSql = await fs.readFile(triagePath, "utf8");
      const stmts = triageSql
        .split(";")
        .map((s) => s.trim())
        .filter((s) => s && !s.split("\n").every((line) => !line.trim() || line.trim().startsWith("--")));
      assert.equal(stmts.length, 8);
      for (let i = 0; i < stmts.length; i += 1) {
        await pool.query(stmts[i]);
      }

      // Also verify v_leads_analyst masked view
      const viewRes = await pool.query(`SELECT email_masked, phone_masked FROM v_leads_analyst WHERE id = $1`, [b1.lead.id]);
      assert.equal(viewRes.rows[0].email_masked, "b***@example.com");
      assert.equal(viewRes.rows[0].phone_masked, "****-0199");
    } finally {
      server.close();
      await pool.end();
    }
  }
);
