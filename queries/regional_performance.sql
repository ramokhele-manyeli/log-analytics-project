--- This query summarizes error rates and average latency by region, highlighting areas needing infrastructure or routing improvements.

SELECT 
    region,
    COUNT(*) AS total_requests,
    ROUND(AVG(latency_ms), 1) AS avg_latency_ms,
    ROUND(COUNT(*) FILTER (WHERE status >= 400) * 100.0 / COUNT(*), 2) AS error_rate_percent
FROM api_logs
GROUP BY region
ORDER BY error_rate_percent DESC, avg_latency_ms DESC;