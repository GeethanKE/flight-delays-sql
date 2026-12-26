-- How delays build through the day, with a running share of all late arrivals.
WITH hourly AS (
    SELECT (crs_dep_time / 100) % 24 AS dep_hour,
           count(*) AS flights,
           count(*) FILTER (WHERE arr_delay_min >= 15) AS late
    FROM flights
    WHERE arr_delay_min IS NOT NULL
    GROUP BY 1
)
SELECT dep_hour, flights,
       round(100.0 * late / flights, 2) AS late_pct,
       round(100.0 * sum(late) OVER (ORDER BY dep_hour) / sum(late) OVER (), 2) AS cumulative_late_share_pct
FROM hourly
ORDER BY dep_hour;
