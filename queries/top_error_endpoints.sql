-- This query identifies endpoints with the most errors (status >= 400),
-- showing both error count and error rate for prioritizing reliability improvements.

SELECT 
    endpoint,
    method,
    COUNT(*) FILTER (WHERE status >= 400) AS error_count,
    COUNT(*) AS total_requests,
    ROUND(COUNT(*) FILTER (WHERE status >= 400) * 100.0 / COUNT(*), 2) AS error_rate_percent
FROM api_logs
GROUP BY endpoint, method
HAVING COUNT(*) > 100 -- Only show endpoints with significant traffic
ORDER BY error_rate_percent DESC, error_count DESC
LIMIT 20;