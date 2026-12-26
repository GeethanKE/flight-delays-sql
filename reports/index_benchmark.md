# Index benchmark

PostgreSQL 16.16 (Ubuntu 16.16-0ubuntu0.24.04.1), 7,001,619 rows. Median `EXPLAIN ANALYZE` execution time of 5 warm-cache runs.

| Query | Without (ms) | With (ms) | Speed-up |
|---|---:|---:|---:|
| 01_airline_monthly_rank | 1,417.3 | 1,445.0 | 1.0x |
| 02_worst_airports | 3,522.1 | 3,244.2 | 1.1x |
| 03_delay_by_hour | 1,270.8 | 1,220.0 | 1.0x |
| 04_airport_daily_trend | 988.4 | 25.9 | 38.2x |
| 05_flight_history | 179.7 | 0.7 | 244.2x |
| 06_aircraft_rotation | 183.5 | 0.3 | 566.3x |
| 07_route_reliability | 217.3 | 2.1 | 103.6x |

Building the indexes took 24.6 s.

Index sizes: `flights_flightno_idx` 48 MB, `flights_natural_key` 368 MB, `flights_origin_date_idx` 50 MB, `flights_pkey` 150 MB, `flights_route_idx` 48 MB, `flights_tail_date_idx` 101 MB.
