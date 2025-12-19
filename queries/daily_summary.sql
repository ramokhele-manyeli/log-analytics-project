-- Daily rollup statistics
-- Business Logic: Summarizes daily request count, average latency, and error rate.
SELECT DATE(timestamp) AS day, COUNT(*) AS total_requests,
  AVG(latency_ms) AS avg_latency,
  SUM(CASE WHEN status_code >= 400 THEN 1 ELSE 0 END) * 1.0 / COUNT(*) AS error_rate
FROM logs
GROUP BY day
ORDER BY day DESC;