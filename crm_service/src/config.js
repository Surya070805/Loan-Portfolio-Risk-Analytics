import "dotenv/config";

export const config = {
  port: Number(process.env.PORT || 4000),
  nodeEnv: process.env.NODE_ENV || "development",
  logLevel: process.env.LOG_LEVEL || "info",
  databaseUrl:
    process.env.DATABASE_URL ||
    "postgres://postgres:postgres@localhost:5432/lendingclub_crm",
  mlApiUrl: (process.env.ML_API_URL || "http://127.0.0.1:8000").replace(/\/+$/, ""),
  mlApiTimeoutMs: Number(process.env.ML_API_TIMEOUT_MS || 15000),
  hfApiUrl: (process.env.HF_API_URL || process.env.ML_API_URL || "http://127.0.0.1:8000").replace(/\/+$/, ""),
  hfToken: process.env.HF_TOKEN || "",
  webhookSecret: process.env.WEBHOOK_SECRET || "dev-webhook-secret",
  allowHttpWebhooks:
    process.env.ALLOW_HTTP_WEBHOOKS === "true" ||
    (process.env.NODE_ENV || "development") !== "production",
  demoMode: process.env.DEMO_MODE !== "false",
  authSecret: process.env.AUTH_SECRET || process.env.WEBHOOK_SECRET || "dev-auth-secret",
  corsOrigins: (
    process.env.CORS_ORIGINS ||
    "https://loan-portfolio-risk-analytics.vercel.app,https://lendingclub-credit-intelligence.streamlit.app,http://localhost:4000,http://127.0.0.1:4000,http://localhost:8501"
  )
    .split(",")
    .map((o) => o.trim().replace(/\/+$/, ""))
    .filter(Boolean),
};
