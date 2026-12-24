import path from "node:path";
import { fileURLToPath } from "node:url";
import express from "express";
import cors from "cors";
import helmet from "helmet";
import rateLimit from "express-rate-limit";
import pinoHttp from "pino-http";
import { config } from "./config.js";
import { checkDbHealth } from "./db.js";
import { checkMlHealth } from "./services/mlClient.js";
import leadsRouter from "./routes/leads.js";
import policyRouter from "./routes/policy.js";
import webhooksRouter from "./routes/webhooks.js";
import { errorHandler, notFoundHandler } from "./middleware/errorHandler.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

export function createApp({ enableLogging = true } = {}) {
  const app = express();

  app.use(helmet({ contentSecurityPolicy: false }));
  app.use(cors());
  app.use(express.json({ limit: "1mb" }));

  if (enableLogging) {
    app.use(pinoHttp({ level: config.logLevel }));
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
      },
    });
  });

  app.use("/api/leads", leadsRouter);
  app.use("/api/policy", policyRouter);
  app.use("/api/webhooks", webhooksRouter);

  // Interactive CRM Console UI
  app.use(express.static(path.join(__dirname, "..", "public")));

  app.use(notFoundHandler);
  app.use(errorHandler);

  return app;
}
