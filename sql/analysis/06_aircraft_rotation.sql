-- Follow one aircraft for a month and see how delay carries from leg to leg.
WITH legs AS (
    SELECT f.flight_date, f.crs_dep_time, o.code AS origin, d.code AS destination,
           f.dep_delay_min, f.arr_delay_min
    FROM flights f
    JOIN airports o ON o.airport_id = f.origin_airport_id
    JOIN airports d ON d.airport_id = f.dest_airport_id
    WHERE f.tail_number = (SELECT tail_number FROM flights
                           WHERE flight_date = DATE '2025-07-01' AND airline_code = 'WN'
                             AND tail_number IS NOT NULL
                           ORDER BY flight_number LIMIT 1)
      AND f.flight_date >= DATE '2025-07-01' AND f.flight_date < DATE '2025-08-01'
      AND NOT f.cancelled
)
SELECT *, row_number() OVER day AS leg_of_day,
       lag(arr_delay_min) OVER day AS inbound_arr_delay
FROM legs
WINDOW day AS (PARTITION BY flight_date ORDER BY crs_dep_time)
ORDER BY flight_date, crs_dep_time;
