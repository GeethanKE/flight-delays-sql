-- Each index serves a query in sql/analysis. See reports/index_benchmark.md for measurements.
CREATE INDEX IF NOT EXISTS flights_origin_date_idx ON flights (origin_airport_id, flight_date);
CREATE INDEX IF NOT EXISTS flights_flightno_idx    ON flights (airline_code, flight_number);
CREATE INDEX IF NOT EXISTS flights_tail_date_idx   ON flights (tail_number, flight_date);
CREATE INDEX IF NOT EXISTS flights_route_idx       ON flights (origin_airport_id, dest_airport_id);
