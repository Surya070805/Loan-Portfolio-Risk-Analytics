import { Router } from "express";
import { z } from "zod";
import { pool } from "../db.js";
import { validateBody } from "../middleware/validate.js";
import { queryPolicyRag } from "../services/mlClient.js";

const router = Router();

const policyQuerySchema = z.object({
  query: z.string().min(3).max(500),
  period_filter: z.string().optional().default("All Periods"),
  top_k: z.coerce.number().int().min(1).max(8).optional().default(4),
  provider: z.enum(["offline", "gemini", "openai"]).optional().default("offline"),
  api_key: z.string().optional().default(""),
});

router.post("/query", validateBody(policyQuerySchema), async (req, res, next) => {
  try {
    const result = await queryPolicyRag(req.validatedBody);

    await pool.query(
      `INSERT INTO policy_checks
        (query_text, period_filter, provider, grounding_score, hallucination, citations_count, total_ms, summary)
       VALUES ($1, $2, $3, $4, $5, $6, $7, $8)`,
      [
        req.validatedBody.query,
        req.validatedBody.period_filter,
        req.validatedBody.provider,
        result.grounding?.grounding_score ?? null,
        result.grounding?.hallucination_flag ?? null,
        result.citations_count ?? null,
        result.metrics?.total_ms ?? null,
        result.analysis?.executive_summary ?? "",
      ]
    );

    res.json(result);
  } catch (err) {
    next(err);
  }
});

router.get("/history", async (_req, res, next) => {
  try {
    const result = await pool.query(
      `SELECT id, query_text, period_filter, provider, grounding_score, hallucination, citations_count, total_ms, created_at
       FROM policy_checks
       ORDER BY created_at DESC
       LIMIT 25`
    );
    res.json({ count: result.rows.length, checks: result.rows });
  } catch (err) {
    next(err);
  }
});

export default router;
