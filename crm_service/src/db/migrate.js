import fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import pg from "pg";
import { config } from "../config.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const SCHEMA_FILE = path.join(__dirname, "..", "..", "db", "schema.sql");
const MIGRATIONS_DIR = path.join(__dirname, "..", "..", "db", "migrations");

/**
 * Zero-dependency, idempotent SQL migration runner.
 * Applies base schema.sql once (CREATE TABLE IF NOT EXISTS) and tracks
 * versioned files inside `db/migrations/` via `schema_migrations`.
 */
export async function runMigrations(connectionString = config.databaseUrl) {
  const client = new pg.Client({ connectionString });
  await client.connect();
  const applied = [];

  try {
    await client.query(`
      CREATE TABLE IF NOT EXISTS schema_migrations (
        version    TEXT PRIMARY KEY,
        applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
      );
    `);

    const baseSchema = await fs.readFile(SCHEMA_FILE, "utf8");
    await client.query(baseSchema);

    const files = (await fs.readdir(MIGRATIONS_DIR))
      .filter((f) => f.endsWith(".sql"))
      .sort();

    const existingRes = await client.query(`SELECT version FROM schema_migrations`);
    const existing = new Set(existingRes.rows.map((r) => r.version));

    for (const file of files) {
      if (existing.has(file)) continue;
      const sql = await fs.readFile(path.join(MIGRATIONS_DIR, file), "utf8");
      await client.query("BEGIN");
      try {
        await client.query(sql);
        await client.query(
          `INSERT INTO schema_migrations (version) VALUES ($1)`,
          [file]
        );
        await client.query("COMMIT");
        applied.push(file);
      } catch (err) {
        await client.query("ROLLBACK");
        throw new Error(`Migration ${file} failed: ${err.message}`);
      }
    }

    return { applied, totalMigrations: files.length };
  } finally {
    await client.end();
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  runMigrations()
    .then((res) => {
      console.log(JSON.stringify(res));
    })
    .catch((err) => {
      console.error(err);
      process.exit(1);
    });
}
