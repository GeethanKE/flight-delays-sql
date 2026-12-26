-- One airport's daily departures with a 7-day rolling late rate.
WITH daily AS (
    SELECT f.flight_date, count(*) AS departures,
           count(*) FILTER (WHERE f.cancelled) AS cancelled,
           count(*) FILTER (WHERE f.dep_delay_min >= 15) AS late
    FROM flights f
    JOIN airports p ON p.airport_id = f.origin_airport_id
    WHERE p.code = 'AUS' AND f.flight_date >= DATE '2025-01-01' AND f.flight_date < DATE '2026-01-01'
    GROUP BY f.flight_date
)
SELECT flight_date, departures, cancelled, late,
       round(100.0 * sum(late) OVER w / nullif(sum(departures - cancelled) OVER w, 0), 2) AS late_pct_7d
FROM daily
WINDOW w AS (ORDER BY flight_date ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)
ORDER BY flight_date;
