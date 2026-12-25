#!/usr/bin/env node
/**
 * Zero-dependency concurrency benchmark for the LendingClub CRM API.
 * Usage:
 *   node scripts/load_test.mjs --url https://loan-portfolio-risk-analytics.vercel.app/health --requests 40 --concurrency 10
 */

function parseArg(name, fallback) {
  const idx = process.argv.indexOf(`--${name}`);
  return idx >= 0 && process.argv[idx + 1] ? process.argv[idx + 1] : fallback;
}

function percentile(sorted, p) {
  if (!sorted.length) return 0;
  const idx = Math.min(sorted.length - 1, Math.ceil((p / 100) * sorted.length) - 1);
  return sorted[Math.max(0, idx)];
}

const targetUrl = parseArg("url", "https://loan-portfolio-risk-analytics.vercel.app/health");
const totalRequests = Number(parseArg("requests", "30"));
const concurrency = Number(parseArg("concurrency", "10"));
const timeoutMs = Number(parseArg("timeout", "15000"));

const latencies = [];
const statusCounts = {};
let errors = 0;
let cursor = 0;

const wallStart = performance.now();

async function worker() {
  while (cursor < totalRequests) {
    const i = cursor++;
    const reqStart = performance.now();
    try {
      const res = await fetch(targetUrl, {
        headers: { "X-Request-ID": `loadtest-${Date.now()}-${i}` },
        signal: AbortSignal.timeout(timeoutMs),
      });
      const elapsed = performance.now() - reqStart;
      latencies.push(elapsed);
      statusCounts[res.status] = (statusCounts[res.status] || 0) + 1;
      if (!res.ok) errors += 1;
      await res.text().catch(() => {});
    } catch (err) {
      const elapsed = performance.now() - reqStart;
      latencies.push(elapsed);
      errors += 1;
      const key = err.name || "ERR";
      statusCounts[key] = (statusCounts[key] || 0) + 1;
    }
  }
}

await Promise.all(Array.from({ length: Math.min(concurrency, totalRequests) }, worker));

const wallSec = (performance.now() - wallStart) / 1000;
latencies.sort((a, b) => a - b);

const summary = {
  target_url: targetUrl,
  total_requests: totalRequests,
  concurrency,
  duration_s: Number(wallSec.toFixed(2)),
  rps: Number((totalRequests / wallSec).toFixed(2)),
  error_count: errors,
  error_rate_pct: Number(((errors / totalRequests) * 100).toFixed(2)),
  p50_ms: Number(percentile(latencies, 50).toFixed(1)),
  p95_ms: Number(percentile(latencies, 95).toFixed(1)),
  p99_ms: Number(percentile(latencies, 99).toFixed(1)),
  max_ms: Number((latencies[latencies.length - 1] || 0).toFixed(1)),
  status_codes: statusCounts,
};

console.log(JSON.stringify(summary, null, 2));
