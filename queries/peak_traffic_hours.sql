-- This query finds the hours of day with the most requests, helping identify peak load periods for scaling and monitoring.

SELECT 
    EXTRACT(hour FROM timestamp) AS hour_of_day,
    COUNT(*) AS request_count
FROM api_logs
GROUP BY hour_of_day
ORDER BY request_count DESC, hour_of_day
LIMIT 24;