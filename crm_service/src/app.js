import path from "node:path";
import { fileURLToPath } from "node:url";
import express from "express";
import cors from "cors";
import helmet from "helmet";
import rateLimit from "express-rate-limit";
import pinoHttp from "pino-http";
import { config } from "./config.js";
import { checkDbHealth } from "./db.js";
import { checkMlHealth, getCircuitBreakerStatus } from "./services/mlClient.js";
import { requestIdMiddleware } from "./middleware/requestId.js";
import { authContextMiddleware, issueToken, VALID_ROLES } from "./middleware/auth.js";
import leadsRouter from "./routes/leads.js";
import applicationsRouter from "./routes/applications.js";
import policyRouter from "./routes/policy.js";
import webhooksRouter from "./routes/webhooks.js";
import { errorHandler, notFoundHandler } from "./middleware/errorHandler.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

export function createApp({ enableLogging = true } = {}) {
  const app = express();

  app.use(helmet({ contentSecurityPolicy: false }));
  app.use(cors());
  app.use(express.json({ limit: "1mb" }));
  app.use(requestIdMiddleware);
  app.use(authContextMiddleware);

  if (enableLogging) {
    app.use(
      pinoHttp({
        level: config.logLevel,
        redact: ["req.headers.authorization"],
        genReqId: (req) => req.traceId,
      })
    );
  }

  app.use(
    "/api",
    rateLimit({
      windowMs: 60 * 1000,
      max: 120,
      standardHeaders: true,
      legacyHeaders: false,
    })
  );

  // Health endpoint checking both PostgreSQL and Python FastAPI ML service
  app.get("/health", async (_req, res) => {
    const [dbCheck, mlCheck] = await Promise.allSettled([
      checkDbHealth(),
      checkMlHealth(),
    ]);

    const dbOk = dbCheck.status === "fulfilled";
    const mlOk = mlCheck.status === "fulfilled";

    res.status(dbOk ? 200 : 503).json({
      service: "lendingclub-crm-service",
      status: dbOk && mlOk ? "ok" : dbOk ? "degraded_ml_offline" : "unhealthy",
      timestamp: new Date().toISOString(),
      dependencies: {
        postgresql: dbOk ? { ...dbCheck.value, status: "up" } : { status: "down", error: dbCheck.reason?.message },
        fastapi_ml: mlOk ? { ...mlCheck.value, status: "up" } : { status: "down", error: mlCheck.reason?.message },
        ml_circuit_breaker: getCircuitBreakerStatus(),
      },
    });
  });

  // Role inspection & demo token minting (demo endpoint disabled when DEMO_MODE=false)
  app.get("/api/auth/whoami", (req, res) => {
    if (!req.user) {
      return res.status(401).json({ error: req.authError || "Authentication required", trace_id: req.traceId });
    }
    return res.json({ user: req.user, demo_mode: config.demoMode, trace_id: req.traceId });
  });

  app.post("/api/auth/demo-token", (req, res) => {
    if (!config.demoMode) {
      return res.status(403).json({ error: "Demo tokens are disabled in strict auth mode", trace_id: req.traceId });
    }
    const role = String(req.body?.role || "junior_analyst").toLowerCase();
    if (!VALID_ROLES.has(role)) {
      return res.status(400).json({ error: "Invalid role", allowed: [...VALID_ROLES] });
    }
    const agent = String(req.body?.agent || "Demo Analyst").slice(0, 80);
    const token = issueToken({ sub: `demo:${role}:${agent}`, role, agent });
    return res.json({ token, role, agent, expires_in: 3600, trace_id: req.traceId });
  });

  app.use("/api/leads", leadsRouter);
  app.use("/api/applications", applicationsRouter);
  app.use("/api/policy", policyRouter);
  app.use("/api/webhooks", webhooksRouter);

  // Interactive CRM Console UI
  app.get("/apply", (_req, res) => res.sendFile(path.join(__dirname, "..", "public", "apply.html")));
  app.use(express.static(path.join(__dirname, "..", "public")));

  app.use(notFoundHandler);
  app.use(errorHandler);

  return app;
}
