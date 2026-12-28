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
import { authContextMiddleware } from "./middleware/auth.js";
import authRouter from "./routes/auth.js";
import leadsRouter from "./routes/leads.js";
import applicationsRouter from "./routes/applications.js";
import policyRouter from "./routes/policy.js";
import webhooksRouter from "./routes/webhooks.js";
import { errorHandler, notFoundHandler } from "./middleware/errorHandler.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

export function createApp({ enableLogging = true } = {}) {
  const app = express();

  app.use(
    helmet({
      contentSecurityPolicy: {
        useDefaults: true,
        directives: {
          defaultSrc: ["'self'"],
          scriptSrc: ["'self'"],
          styleSrc: ["'self'", "'unsafe-inline'"],
          imgSrc: ["'self'", "data:"],
          connectSrc: ["'self'"],
          objectSrc: ["'none'"],
          frameAncestors: ["'none'"],
          baseUri: ["'self'"],
          formAction: ["'self'"],
        },
      },
      strictTransportSecurity: {
        maxAge: 31536000,
        includeSubDomains: true,
      },
      referrerPolicy: { policy: "strict-origin-when-cross-origin" },
    })
  );

  const allowedOrigins = new Set(config.corsOrigins);
  app.use(
    cors({
      origin(origin, callback) {
        // Allow same-origin / server-to-server / curl requests (no Origin header)
        if (!origin) return callback(null, true);
        const normalized = origin.replace(/\/+$/, "");
        if (allowedOrigins.has(normalized)) return callback(null, true);
        return callback(null, false);
      },
      credentials: true,
    })
  );
  app.use(express.json({ limit: "1mb" }));
  app.use(requestIdMiddleware);
  app.use(authContextMiddleware);

  if (enableLogging) {
    app.use(
      pinoHttp({
        level: config.logLevel,
        redact: ["req.headers.authorization", "req.headers.cookie", 'res.headers["set-cookie"]'],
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

  app.use("/api/auth", authRouter);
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
