import { Router } from "express";
import rateLimit from "express-rate-limit";
import { z } from "zod";
import { config } from "../config.js";
import { pool } from "../db.js";
import { validateBody } from "../middleware/validate.js";
import { issueToken, VALID_ROLES } from "../middleware/auth.js";
import { hashPassword, verifyPassword } from "../utils/password.js";

const router = Router();

const authLimiter = rateLimit({
  windowMs: 15 * 60 * 1000,
  max: 20,
  standardHeaders: true,
  legacyHeaders: false,
  message: { error: "Too many auth attempts. Please try again in 15 minutes." },
});

const registerSchema = z.object({
  full_name: z.string().trim().min(2).max(120),
  email: z.string().trim().email().max(160),
  password: z.string().min(8).max(128),
  // Never allow self-registering as admin or risk_manager
  role: z.enum(["applicant", "broker", "junior_analyst"]).optional().default("applicant"),
});

const loginSchema = z.object({
  email: z.string().trim().email().max(160),
  password: z.string().min(1).max(128),
});

function setAuthCookie(res, token) {
  res.cookie("auth_token", token, {
    httpOnly: true,
    sameSite: "lax",
    secure: config.nodeEnv === "production",
    maxAge: 60 * 60 * 1000,
    path: "/",
  });
}

router.post("/register", authLimiter, validateBody(registerSchema), async (req, res, next) => {
  try {
    const { full_name, password, role } = req.validatedBody;
    const email = req.validatedBody.email.toLowerCase();
    const passwordHash = await hashPassword(password);

    const existing = await pool.query(`SELECT id FROM users WHERE LOWER(email) = LOWER($1)`, [email]);
    if (existing.rows.length) {
      return res.status(409).json({
        error: "An account with this email already exists.",
        trace_id: req.traceId,
      });
    }

    const inserted = await pool.query(
      `INSERT INTO users (email, password_hash, full_name, role, assigned_agent)
       VALUES ($1, $2, $3, $4, $5)
       RETURNING id, email, full_name, role, created_at`,
      [email, passwordHash, full_name, role, full_name]
    );

    const user = inserted.rows[0];
    const token = issueToken({ sub: user.id, role: user.role, agent: user.full_name });
    setAuthCookie(res, token);

    return res.status(201).json({
      user,
      token,
      expires_in: 3600,
      trace_id: req.traceId,
    });
  } catch (err) {
    if (err?.code === "23505") {
      return res.status(409).json({ error: "An account with this email already exists.", trace_id: req.traceId });
    }
    if (err?.code === "42P01") {
      return res.status(503).json({
        error: "Auth users table not migrated yet. Run migration 005_users_auth.sql.",
        trace_id: req.traceId,
      });
    }
    return next(err);
  }
});

router.post("/login", authLimiter, validateBody(loginSchema), async (req, res, next) => {
  try {
    const email = req.validatedBody.email.toLowerCase();
    const { password } = req.validatedBody;

    const result = await pool.query(
      `SELECT id, email, password_hash, full_name, role, assigned_agent, is_active
       FROM users
       WHERE LOWER(email) = LOWER($1)
       LIMIT 1`,
      [email]
    );
    const user = result.rows[0];
    if (!user || !user.is_active) {
      return res.status(401).json({ error: "Invalid email or password.", trace_id: req.traceId });
    }

    const ok = await verifyPassword(password, user.password_hash);
    if (!ok) {
      return res.status(401).json({ error: "Invalid email or password.", trace_id: req.traceId });
    }

    await pool.query(`UPDATE users SET last_login_at = NOW(), updated_at = NOW() WHERE id = $1`, [user.id]);

    const token = issueToken({
      sub: user.id,
      role: user.role,
      agent: user.assigned_agent || user.full_name,
    });
    setAuthCookie(res, token);

    return res.json({
      user: {
        id: user.id,
        email: user.email,
        full_name: user.full_name,
        role: user.role,
      },
      token,
      expires_in: 3600,
      trace_id: req.traceId,
    });
  } catch (err) {
    if (err?.code === "42P01") {
      return res.status(503).json({
        error: "Auth users table not migrated yet. Run migration 005_users_auth.sql.",
        trace_id: req.traceId,
      });
    }
    return next(err);
  }
});

router.post("/logout", (_req, res) => {
  res.clearCookie("auth_token", {
    httpOnly: true,
    sameSite: "lax",
    secure: config.nodeEnv === "production",
    path: "/",
  });
  return res.json({ status: "signed_out" });
});

router.get("/whoami", (req, res) => {
  if (!req.user) {
    return res.status(401).json({ error: req.authError || "Authentication required", trace_id: req.traceId });
  }
  return res.json({ user: req.user, demo_mode: config.demoMode, trace_id: req.traceId });
});

router.post("/demo-token", (req, res) => {
  if (!config.demoMode) {
    return res.status(403).json({ error: "Demo tokens are disabled in strict auth mode", trace_id: req.traceId });
  }
  const role = String(req.body?.role || "junior_analyst").toLowerCase();
  if (!VALID_ROLES.has(role)) {
    return res.status(400).json({ error: "Invalid role", allowed: [...VALID_ROLES] });
  }
  const agent = String(req.body?.agent || "Demo Analyst").slice(0, 80);
  const token = issueToken({ sub: `demo:${role}:${agent}`, role, agent });
  setAuthCookie(res, token);
  return res.json({ token, role, agent, expires_in: 3600, trace_id: req.traceId });
});

export default router;
