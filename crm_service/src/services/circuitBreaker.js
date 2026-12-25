/**
 * Minimal fail-fast Circuit Breaker for upstream ML/RAG calls.
 * States: CLOSED (normal) -> OPEN (fail fast during cooldown) -> HALF_OPEN (single probe).
 */
export class CircuitBreaker {
  constructor({
    name = "upstream",
    failureThreshold = 3,
    cooldownMs = 15000,
    nowFn = () => Date.now(),
  } = {}) {
    this.name = name;
    this.failureThreshold = failureThreshold;
    this.cooldownMs = cooldownMs;
    this.nowFn = nowFn;
    this.state = "CLOSED";
    this.failureCount = 0;
    this.openedAt = null;
  }

  canExecute() {
    if (this.state === "CLOSED") return true;
    if (this.state === "OPEN") {
      if (this.nowFn() - this.openedAt >= this.cooldownMs) {
        this.state = "HALF_OPEN";
        return true;
      }
      return false;
    }
    // HALF_OPEN allows a single probe
    return true;
  }

  recordSuccess() {
    this.state = "CLOSED";
    this.failureCount = 0;
    this.openedAt = null;
  }

  recordFailure() {
    this.failureCount += 1;
    if (this.state === "HALF_OPEN" || this.failureCount >= this.failureThreshold) {
      this.state = "OPEN";
      this.openedAt = this.nowFn();
    }
  }

  snapshot() {
    return {
      name: this.name,
      state: this.state,
      failureCount: this.failureCount,
      failureThreshold: this.failureThreshold,
      cooldownMs: this.cooldownMs,
    };
  }

  async execute(fn) {
    if (!this.canExecute()) {
      const err = new Error(
        `Circuit breaker OPEN for ${this.name} (failing fast after ${this.failureCount} consecutive failures)`
      );
      err.statusCode = 503;
      err.code = "CIRCUIT_OPEN";
      throw err;
    }
    try {
      const result = await fn();
      this.recordSuccess();
      return result;
    } catch (err) {
      this.recordFailure();
      throw err;
    }
  }
}
