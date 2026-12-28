import fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import pg from "pg";
import { config } from "./config.js";

const { Pool } = pg;
const __dirname = path.dirname(fileURLToPath(import.meta.url));

export const pool = new Pool({
  connectionString: config.databaseUrl,
  max: 10,
  idleTimeoutMillis: 30000,
  connectionTimeoutMillis: 5000,
});

export async function initSchema() {
  const schemaPath = path.join(__dirname, "..", "db", "schema.sql");
  const [base, intake] = await Promise.all([
    fs.readFile(schemaPath, "utf8"),
    fs.readFile(path.join(__dirname, "..", "db", "migrations", "004_stage0_intake.sql"), "utf8"),
  ]);
  await pool.query(base + "\n" + intake);
}

export async function checkDbHealth() {
  const result = await pool.query("SELECT NOW() AS now, current_database() AS db");
  return result.rows[0];
}
