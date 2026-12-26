-- Monthly late-arrival rate per airline, ranked, with change from the previous month.
WITH monthly AS (
    SELECT source_month, airline_code, count(*) AS flights,
           avg((arr_delay_min >= 15)::int) AS late_rate
    FROM flights
    WHERE arr_delay_min IS NOT NULL
    GROUP BY source_month, airline_code
)
SELECT m.source_month, a.name, m.flights,
       round(m.late_rate * 100, 2) AS late_pct,
       rank() OVER (PARTITION BY m.source_month ORDER BY m.late_rate) AS rank_in_month,
       round((m.late_rate - lag(m.late_rate) OVER (PARTITION BY m.airline_code ORDER BY m.source_month)) * 100, 2)
           AS change_pts
FROM monthly m
JOIN airlines a USING (airline_code)
ORDER BY m.source_month, rank_in_month;
