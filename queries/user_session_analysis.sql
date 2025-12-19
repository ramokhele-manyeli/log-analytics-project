-- This query calculates the average number of requests and session duration for each user type, revealing engagement patterns.

SELECT 
    l.user_type,
    COUNT(DISTINCT s.session_id) AS session_count,
    ROUND(AVG(s.session_length), 2) AS avg_requests_per_session,
    ROUND(AVG(EXTRACT('epoch' FROM (s.session_end - s.session_start)) / 60), 2) AS avg_session_duration_min
FROM session_events s
JOIN api_logs l ON s.session_id = l.session_id
GROUP BY l.user_type
ORDER BY avg_requests_per_session DESC;