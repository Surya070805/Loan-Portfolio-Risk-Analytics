import { createApp } from "../src/app.js";
import { initSchema } from "../src/db.js";

const app = createApp();

// Initialize PostgreSQL schema once per warm serverless instance
let schemaReadyPromise = null;
function ensureSchema() {
  if (!schemaReadyPromise) {
    schemaReadyPromise = initSchema().catch((err) => {
      schemaReadyPromise = null;
      console.warn("[db] Schema init skipped:", err.message);
    });
  }
  return schemaReadyPromise;
}

export default async function handler(req, res) {
  await ensureSchema();
  return app(req, res);
}
