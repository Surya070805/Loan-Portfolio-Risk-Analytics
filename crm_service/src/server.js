import { config } from "./config.js";
import { createApp } from "./app.js";
import { initSchema, pool } from "./db.js";

const app = createApp();

async function start() {
  try {
    await initSchema();
    console.log("[db] PostgreSQL schema verified");
  } catch (err) {
    console.warn(`[db] Warning: could not initialize schema on startup (${err.message}). Retrying on requests.`);
  }

  const server = app.listen(config.port, () => {
    console.log(`[crm] Node.js Underwriting CRM running on http://localhost:${config.port}`);
    console.log(`[crm] Linked FastAPI ML Engine: ${config.mlApiUrl}`);
  });

  const shutdown = async (signal) => {
    console.log(`[crm] Received ${signal}, shutting down gracefully...`);
    server.close(async () => {
      await pool.end().catch(() => {});
      process.exit(0);
    });
  };

  process.on("SIGINT", () => shutdown("SIGINT"));
  process.on("SIGTERM", () => shutdown("SIGTERM"));
}

start();
