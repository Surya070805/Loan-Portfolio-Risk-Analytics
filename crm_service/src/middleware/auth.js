import crypto from "node:crypto";
import { config } from "../config.js";

export const VALID_ROLES = new Set([
  "admin",
  "risk_manager",
  "junior_analyst",
  "auditor",
  "applicant",
  "broker",
]);

function readCookie(req, name) {
  const raw = req.get("cookie") || "";
  for (const part of raw.split(";")) {
    const idx = part.indexOf("=");
    if (idx === -1) continue;
    if (part.slice(0, idx).trim() === name) {
      return decodeURIComponent(part.slice(idx + 1).trim());
    }
  }
  return null;
}

function base64UrlEncode(input) {
  return Buffer.from(input).toString("base64url");
}

function base64UrlDecode(input) {
  return Buffer.from(input, "base64url").toString("utf8");
}

/**
 * Signs a compact HS256 JWT-compatible token using Node built-in crypto (zero extra dependency).
 */
export function issueToken(claims, { secret = config.authSecret, ttlSeconds = 3600 } = {}) {
  const now = Math.floor(Date.now() / 1000);
  const header = base64UrlEncode(JSON.stringify({ alg: "HS256", typ: "JWT" }));
  const payload = base64UrlEncode(
    JSON.stringify({
      sub: claims.sub,
      role: claims.role,
      agent: claims.agent || claims.sub,
      region: claims.region || "US-WEST",
      iat: now,
      exp: now + ttlSeconds,
    })
  );
  const sig = crypto
    .createHmac("sha256", secret)
    .update(`${header}.${payload}`)
    .digest("base64url");
  return `${header}.${payload}.${sig}`;
}

export function verifyToken(token, { secret = config.authSecret } = {}) {
  if (!token || typeof token !== "string") return null;
  const parts = token.split(".");
  if (parts.length !== 3) return null;
  const [header, payload, signature] = parts;

  const expected = crypto
    .createHmac("sha256", secret)
    .update(`${header}.${payload}`)
    .digest("base64url");

  const sigBuf = Buffer.from(signature);
  const expBuf = Buffer.from(expected);
  if (sigBuf.length !== expBuf.length || !crypto.timingSafeEqual(sigBuf, expBuf)) {
    return null;
  }

  try {
    const claims = JSON.parse(base64UrlDecode(payload));
    if (claims.exp && claims.exp < Math.floor(Date.now() / 1000)) {
      return null;
    }
    if (!VALID_ROLES.has(claims.role)) return null;
    return claims;
  } catch {
    return null;
  }
}

export function maskLeadPii(lead) {
  if (!lead) return lead;
  const maskEmail = (e) => {
    if (!e || !e.includes("@")) return "";
    const [local, domain] = e.split("@");
    return `${local.slice(0, 1)}***@${domain}`;
  };
  const maskPhone = (p) => {
    const digits = String(p || "").replace(/[^0-9]/g, "");
    return digits ? `****-${digits.slice(-4)}` : "";
  };
  return {
    ...lead,
    email: maskEmail(lead.email),
    phone: maskPhone(lead.phone),
    applicant_address: "[REDACTED — junior_analyst role]",
    pii_masked: true,
  };
}

/**
 * Resolves verified `req.user` from Bearer JWT.
 * When `config.demoMode` is true, allows zero-login demo access (defaults to risk_manager)
 * or explicit `X-Demo-Role` header so recruiters can interactively verify RBAC & PII masking.
 */
export function authContextMiddleware(req, _res, next) {
  const authHeader = req.get("authorization") || "";
  const bearerToken = authHeader.toLowerCase().startsWith("bearer ")
    ? authHeader.slice(7).trim()
    : null;
  const token = bearerToken || readCookie(req, "auth_token");

  if (token) {
    const claims = verifyToken(token);
    if (claims) {
      req.user = {
        id: claims.sub,
        role: claims.role,
        agent: claims.agent || claims.sub,
        region: claims.region || "US-WEST",
        authenticated: true,
      };
      return next();
    }
    req.authError = "Invalid or expired bearer token";
  }

  if (config.demoMode) {
    const demoRoleRaw = (req.get("x-demo-role") || "risk_manager").trim().toLowerCase();
    const demoRole = VALID_ROLES.has(demoRoleRaw) ? demoRoleRaw : "risk_manager";
    const demoAgent = (req.get("x-demo-agent") || "Unassigned").trim().slice(0, 80);
    req.user = {
      id: `demo:${demoRole}`,
      role: demoRole,
      agent: demoAgent,
      region: (req.get("x-demo-region") || "US-WEST").trim().slice(0, 40),
      authenticated: false,
      demo: true,
    };
  }
  return next();
}

export function requireRole(...allowedRoles) {
  const allowed = new Set(allowedRoles);
  return (req, res, next) => {
    if (!req.user) {
      return res.status(401).json({
        error: req.authError || "Authentication required",
        trace_id: req.traceId,
      });
    }
    if (!allowed.has(req.user.role)) {
      return res.status(403).json({
        error: "Forbidden: insufficient role",
        required_roles: allowedRoles,
        current_role: req.user.role,
        trace_id: req.traceId,
      });
    }
    return next();
  };
}
