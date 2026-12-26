-- Which airline is most reliable on one route, month by month.
WITH route AS (
    SELECT f.source_month, f.airline_code, count(*) AS flights,
           avg((f.arr_delay_min >= 15)::int) AS late_rate
    FROM flights f
    JOIN airports o ON o.airport_id = f.origin_airport_id
    JOIN airports d ON d.airport_id = f.dest_airport_id
    WHERE o.code = 'DAL' AND d.code = 'HOU' AND f.arr_delay_min IS NOT NULL
    GROUP BY f.source_month, f.airline_code
)
SELECT r.source_month, a.name, r.flights, round(r.late_rate * 100, 2) AS late_pct,
       rank() OVER (PARTITION BY r.source_month ORDER BY r.late_rate) AS route_rank
FROM route r
JOIN airlines a USING (airline_code)
ORDER BY r.source_month, route_rank;
