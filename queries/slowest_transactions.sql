-- Top 100 slowest requests
-- Business Logic: Lists the 100 requests with the highest latency.
SELECT *
FROM logs
ORDER BY latency_ms DESC
LIMIT 100;