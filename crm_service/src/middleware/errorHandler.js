export function notFoundHandler(req, res) {
  res.status(404).json({ error: `Route not found: ${req.method} ${req.originalUrl}` });
}

export function errorHandler(err, req, res, _next) {
  const status = err.statusCode || (err.code === "22P02" ? 400 : 500);
  if (req.log) {
    req.log.error({ err, status }, "Request failed");
  }
  res.status(status).json({
    error: status >= 500 ? "Internal server error" : err.message,
    ...(process.env.NODE_ENV !== "production" && { detail: err.message }),
  });
}
