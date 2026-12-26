-- Idempotent: safe to run before every load.
CREATE TABLE IF NOT EXISTS airlines (
    airline_code text PRIMARY KEY CHECK (airline_code ~ '^[A-Z0-9]{2}$'),
    name         text NOT NULL
);

CREATE TABLE IF NOT EXISTS airports (
    airport_id integer PRIMARY KEY,               -- BTS AirportID, stable over time
    code       text NOT NULL UNIQUE CHECK (code ~ '^[A-Z0-9]{3}$'),
    city       text,
    state      text
);

CREATE TABLE IF NOT EXISTS flights (
    flight_id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    flight_date       date     NOT NULL,
    airline_code      text     NOT NULL REFERENCES airlines,
    flight_number     integer  NOT NULL CHECK (flight_number > 0),
    tail_number       text,
    origin_airport_id integer  NOT NULL REFERENCES airports,
    dest_airport_id   integer  NOT NULL REFERENCES airports,
    crs_dep_time      smallint NOT NULL CHECK (crs_dep_time BETWEEN 0 AND 2400 AND crs_dep_time % 100 < 60),
    crs_arr_time      smallint NOT NULL CHECK (crs_arr_time BETWEEN 0 AND 2400 AND crs_arr_time % 100 < 60),
    crs_elapsed_min   smallint,
    distance_miles    smallint NOT NULL CHECK (distance_miles > 0),
    dep_delay_min     smallint,
    arr_delay_min     smallint,
    cancelled         boolean  NOT NULL,
    cancellation_code text     CHECK (cancellation_code IN ('A','B','C','D')),
    diverted          boolean  NOT NULL,
    carrier_delay_min       smallint CHECK (carrier_delay_min >= 0),
    weather_delay_min       smallint CHECK (weather_delay_min >= 0),
    nas_delay_min           smallint CHECK (nas_delay_min >= 0),
    security_delay_min      smallint CHECK (security_delay_min >= 0),
    late_aircraft_delay_min smallint CHECK (late_aircraft_delay_min >= 0),
    source_month      date     NOT NULL CHECK (EXTRACT(DAY FROM source_month) = 1),
    CONSTRAINT flights_natural_key UNIQUE
        (flight_date, airline_code, flight_number, origin_airport_id, dest_airport_id, crs_dep_time),
    CONSTRAINT different_airports CHECK (origin_airport_id <> dest_airport_id),
    CONSTRAINT date_in_source_month CHECK
        (flight_date >= source_month AND flight_date < source_month + INTERVAL '1 month'),
    CONSTRAINT cancelled_has_no_arrival CHECK (NOT cancelled OR arr_delay_min IS NULL)
);

CREATE TABLE IF NOT EXISTS load_log (
    source_month   date PRIMARY KEY,
    source_file    text        NOT NULL,
    sha256         text        NOT NULL,
    rows_read      integer     NOT NULL,
    rows_loaded    integer     NOT NULL,
    rows_rejected  integer     NOT NULL,
    rows_duplicate integer     NOT NULL,
    loaded_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS rejected_rows (
    source_month date    NOT NULL,
    line_no      integer NOT NULL,
    reason       text    NOT NULL,
    raw          jsonb   NOT NULL,
    PRIMARY KEY (source_month, line_no)
);
