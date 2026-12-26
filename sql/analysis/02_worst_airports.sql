-- Busy origin airports ranked by departure delays, compared with the national rate.
WITH departures AS (
    SELECT origin_airport_id, count(*) AS flights,
           avg((dep_delay_min >= 15)::int) AS late_rate,
           percentile_cont(0.9) WITHIN GROUP (ORDER BY dep_delay_min) AS p90_delay
    FROM flights
    WHERE NOT cancelled AND dep_delay_min IS NOT NULL
    GROUP BY origin_airport_id
)
SELECT p.code, p.city, d.flights,
       round(d.late_rate * 100, 2) AS late_dep_pct,
       d.p90_delay,
       round((d.late_rate - sum(d.late_rate * d.flights) OVER () / sum(d.flights) OVER ()) * 100, 2)
           AS vs_national_pts,
       dense_rank() OVER (ORDER BY d.late_rate DESC) AS delay_rank
FROM departures d
JOIN airports p ON p.airport_id = d.origin_airport_id
WHERE d.flights >= 20000
ORDER BY delay_rank
LIMIT 20;
