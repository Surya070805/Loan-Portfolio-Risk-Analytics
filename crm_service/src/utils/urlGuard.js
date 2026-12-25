import dns from "node:dns/promises";
import net from "node:net";

const BLOCKED_HOSTNAMES = new Set([
  "localhost",
  "localhost.localdomain",
  "metadata.google.internal",
  "metadata.goog",
]);

function ipv4ToInt(ip) {
  return ip
    .split(".")
    .map((octet) => Number(octet))
    .reduce((acc, oct) => ((acc << 8) + oct) >>> 0, 0);
}

function inCidr4(ip, base, bits) {
  const mask = bits === 0 ? 0 : (~0 << (32 - bits)) >>> 0;
  return (ipv4ToInt(ip) & mask) === (ipv4ToInt(base) & mask);
}

/**
 * Returns true if an IPv4 or IPv6 literal points to a loopback, link-local,
 * cloud metadata, multicast, or private internal network address.
 */
export function isPrivateOrReservedIp(ip) {
  const clean = String(ip || "").trim().toLowerCase();
  if (clean.startsWith("::ffff:")) {
    return isPrivateOrReservedIp(clean.slice(7));
  }

  const version = net.isIP(clean);
  if (version === 4) {
    return (
      inCidr4(clean, "0.0.0.0", 8) ||
      inCidr4(clean, "10.0.0.0", 8) ||
      inCidr4(clean, "100.64.0.0", 10) ||
      inCidr4(clean, "127.0.0.0", 8) ||
      inCidr4(clean, "169.254.0.0", 16) || // AWS/GCP/Azure metadata
      inCidr4(clean, "172.16.0.0", 12) ||
      inCidr4(clean, "192.168.0.0", 16) ||
      inCidr4(clean, "224.0.0.0", 4) ||
      inCidr4(clean, "240.0.0.0", 4)
    );
  }
  if (version === 6) {
    return (
      clean === "::" ||
      clean === "::1" ||
      clean.startsWith("fc") ||
      clean.startsWith("fd") ||
      clean.startsWith("fe8") ||
      clean.startsWith("fe9") ||
      clean.startsWith("fea") ||
      clean.startsWith("feb") ||
      clean.startsWith("ff")
    );
  }
  return false;
}

/**
 * Validates a webhook target URL to block SSRF attacks.
 * By default requires HTTPS in production and rejects loopback/private/metadata IPs.
 */
export async function validateWebhookUrl(
  rawUrl,
  { allowHttp = false, resolveDns = true } = {}
) {
  let parsed;
  try {
    parsed = new URL(rawUrl);
  } catch {
    return { ok: false, reason: "Invalid webhook URL format." };
  }

  const allowedProtocols = allowHttp ? new Set(["https:", "http:"]) : new Set(["https:"]);
  if (!allowedProtocols.has(parsed.protocol)) {
    return {
      ok: false,
      reason: allowHttp
        ? "Webhook URL must use http:// or https://."
        : "Webhook URL must use https:// in production.",
    };
  }

  if (parsed.username || parsed.password) {
    return { ok: false, reason: "Webhook URL must not embed credentials." };
  }

  const hostname = parsed.hostname.replace(/^\[|\]$/g, "").toLowerCase();
  if (
    BLOCKED_HOSTNAMES.has(hostname) ||
    hostname.endsWith(".localhost") ||
    hostname.endsWith(".local") ||
    hostname.endsWith(".internal")
  ) {
    return { ok: false, reason: `Blocked internal/local hostname: ${hostname}` };
  }

  if (net.isIP(hostname) && isPrivateOrReservedIp(hostname)) {
    return { ok: false, reason: `Blocked private or reserved IP address: ${hostname}` };
  }

  if (resolveDns && !net.isIP(hostname)) {
    try {
      const addresses = await dns.lookup(hostname, { all: true });
      for (const entry of addresses) {
        if (isPrivateOrReservedIp(entry.address)) {
          return {
            ok: false,
            reason: `Hostname ${hostname} resolves to blocked private/reserved IP (${entry.address}).`,
          };
        }
      }
    } catch {
      // Allow DNS failure to fail at delivery/retry stage if caller uses test domains? No, reject unresolvable in prod?
      // Better: fail safe with clear validation message only if DNS explicitly fails in non-test environments.
      return { ok: false, reason: `Unable to resolve webhook hostname: ${hostname}` };
    }
  }

  return { ok: true, normalizedUrl: parsed.toString() };
}
