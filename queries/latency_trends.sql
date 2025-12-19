-- This query tracks daily average, p95, and p99 latency for each endpoint over the last 7 days to spot performance regressions.

SELECT 
    date_trunc('day', timestamp) AS day,
    endpoint,
    method,
    ROUND(AVG(latency_ms), 1) AS avg_latency_ms,
    approx_quantile(latency_ms, 0.95) AS p95_latency_ms,
    approx_quantile(latency_ms, 0.99) AS p99_latency_ms
FROM api_logs
WHERE timestamp >= CURRENT_DATE - INTERVAL 7 DAY
GROUP BY day, endpoint, method
ORDER BY day DESC, endpoint;