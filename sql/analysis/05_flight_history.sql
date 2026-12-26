-- History of one flight number, with the previous operation's delay beside each one.
SELECT f.flight_date, o.code AS origin, d.code AS destination, f.arr_delay_min,
       lag(f.arr_delay_min) OVER leg AS previous_arr_delay,
       round(avg((f.arr_delay_min >= 15)::int)
             OVER (leg ROWS BETWEEN 30 PRECEDING AND 1 PRECEDING) * 100, 1) AS late_pct_prior_30
FROM flights f
JOIN airports o ON o.airport_id = f.origin_airport_id
JOIN airports d ON d.airport_id = f.dest_airport_id
WHERE f.airline_code = 'WN' AND f.flight_number = 1
WINDOW leg AS (PARTITION BY f.origin_airport_id, f.dest_airport_id ORDER BY f.flight_date, f.crs_dep_time)
ORDER BY f.flight_date DESC, f.crs_dep_time;
