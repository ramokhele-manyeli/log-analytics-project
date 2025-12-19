-- Correlation between services
-- Business Logic: Examines correlation of error rates or latency between different services (example assumes service column).
SELECT a.service AS service_a, b.service AS service_b,
  CORR(a.latency_ms, b.latency_ms) AS latency_correlation
FROM logs a
JOIN logs b ON a.timestamp = b.timestamp AND a.service < b.service
GROUP BY service_a, service_b;