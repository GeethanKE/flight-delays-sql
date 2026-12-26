"""Load monthly BTS files into PostgreSQL.

    python -m flightdelay.load data/raw/ontime_2025-01.zip [more files...]

One file is one month and one transaction. Loading a month replaces that month,
so reruns never duplicate rows and BTS revisions are picked up. An unchanged
file (same SHA-256) is skipped unless --force is given.
"""
import argparse
import csv
import io
import json
import time
import zipfile
from collections import Counter
from contextlib import contextmanager
from datetime import date
from pathlib import Path

import psycopg

from . import db
from .download import sha256
from .reference import AIRLINES

# staging column -> accepted header names (PREZIP style, then custom-download style)
COLUMNS = {
    "flight_date": ("FlightDate", "FL_DATE"),
    "airline": ("Reporting_Airline", "OP_UNIQUE_CARRIER"),
    "flight_number": ("Flight_Number_Reporting_Airline", "OP_CARRIER_FL_NUM"),
    "tail_number": ("Tail_Number", "TAIL_NUM"),
    "origin_id": ("OriginAirportID", "ORIGIN_AIRPORT_ID"),
    "origin": ("Origin", "ORIGIN"),
    "origin_city": ("OriginCityName", "ORIGIN_CITY_NAME"),
    "origin_state": ("OriginState", "ORIGIN_STATE_ABR"),
    "dest_id": ("DestAirportID", "DEST_AIRPORT_ID"),
    "dest": ("Dest", "DEST"),
    "dest_city": ("DestCityName", "DEST_CITY_NAME"),
    "dest_state": ("DestState", "DEST_STATE_ABR"),
    "crs_dep": ("CRSDepTime", "CRS_DEP_TIME"),
    "crs_arr": ("CRSArrTime", "CRS_ARR_TIME"),
    "crs_elapsed": ("CRSElapsedTime", "CRS_ELAPSED_TIME"),
    "distance": ("Distance", "DISTANCE"),
    "dep_delay": ("DepDelay", "DEP_DELAY"),
    "arr_delay": ("ArrDelay", "ARR_DELAY"),
    "cancelled": ("Cancelled", "CANCELLED"),
    "cancel_code": ("CancellationCode", "CANCELLATION_CODE"),
    "diverted": ("Diverted", "DIVERTED"),
    "carrier_delay": ("CarrierDelay", "CARRIER_DELAY"),
    "weather_delay": ("WeatherDelay", "WEATHER_DELAY"),
    "nas_delay": ("NASDelay", "NAS_DELAY"),
    "security_delay": ("SecurityDelay", "SECURITY_DELAY"),
    "late_aircraft_delay": ("LateAircraftDelay", "LATE_AIRCRAFT_DELAY"),
}

# First matching rule wins. NUM accepts "12", "-3" and "12.00".
NUM = r"'^-?\d{1,4}(\.0+)?$'"
TIME = r"'^(([01]?\d|2[0-3])?[0-5]\d|2400)$'"
REASON = f"""
CASE
  WHEN flight_date IS NULL OR NOT pg_input_is_valid(flight_date, 'date') THEN 'bad_date'
  WHEN date_trunc('month', flight_date::date) <> %(month)s THEN 'wrong_month'
  WHEN airline IS NULL OR airline !~ '^[A-Z0-9]{{2}}$' THEN 'bad_airline'
  WHEN flight_number IS NULL OR flight_number !~ '^[1-9]\\d{{0,4}}$' THEN 'bad_flight_number'
  WHEN origin_id IS NULL OR origin_id !~ '^\\d{{1,6}}$' OR origin IS NULL
       OR origin !~ '^[A-Z0-9]{{3}}$' THEN 'bad_origin'
  WHEN dest_id IS NULL OR dest_id !~ '^\\d{{1,6}}$' OR dest IS NULL
       OR dest !~ '^[A-Z0-9]{{3}}$' THEN 'bad_destination'
  WHEN origin_id = dest_id THEN 'same_origin_destination'
  WHEN crs_dep IS NULL OR crs_dep !~ {TIME} THEN 'bad_scheduled_departure'
  WHEN crs_arr IS NULL OR crs_arr !~ {TIME} THEN 'bad_scheduled_arrival'
  WHEN CASE WHEN distance ~ {NUM} THEN distance::numeric <= 0 ELSE true END THEN 'bad_distance'
  WHEN cancelled IS NULL OR cancelled !~ '^[01](\\.0+)?$' THEN 'bad_cancelled_flag'
  WHEN diverted IS NULL OR diverted !~ '^[01](\\.0+)?$' THEN 'bad_diverted_flag'
  WHEN cancel_code IS NOT NULL AND cancel_code !~ '^[ABCD]$' THEN 'bad_cancel_code'
  WHEN concat_ws(',', crs_elapsed, dep_delay, arr_delay, carrier_delay, weather_delay, nas_delay,
                 security_delay, late_aircraft_delay) !~ '^(-?\\d{{1,4}}(\\.0+)?(,|$))*$' THEN 'bad_number'
  WHEN LEAST(carrier_delay::numeric, weather_delay::numeric, nas_delay::numeric,
             security_delay::numeric, late_aircraft_delay::numeric) < 0 THEN 'negative_delay_cause'
  WHEN cancelled::numeric = 1 AND arr_delay IS NOT NULL THEN 'cancelled_with_arrival'
END
"""

INSERT_FLIGHTS = """
INSERT INTO flights (flight_date, airline_code, flight_number, tail_number, origin_airport_id,
    dest_airport_id, crs_dep_time, crs_arr_time, crs_elapsed_min, distance_miles, dep_delay_min,
    arr_delay_min, cancelled, cancellation_code, diverted, carrier_delay_min, weather_delay_min,
    nas_delay_min, security_delay_min, late_aircraft_delay_min, source_month)
SELECT flight_date::date, airline, flight_number::int, tail_number, origin_id::int, dest_id::int,
    crs_dep::smallint, crs_arr::smallint, crs_elapsed::numeric, distance::numeric,
    dep_delay::numeric, arr_delay::numeric, cancelled::numeric = 1, cancel_code,
    diverted::numeric = 1, carrier_delay::numeric, weather_delay::numeric, nas_delay::numeric,
    security_delay::numeric, late_aircraft_delay::numeric, %(month)s
FROM staging WHERE reason IS NULL AND NOT duplicate
ORDER BY flight_date::date, origin_id::int
"""


@contextmanager
def open_csv(path: Path):
    """Yield a text stream for a .csv file or for the CSV inside a .zip, without unpacking to disk."""
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as archive:
            name = next(n for n in archive.namelist() if n.lower().endswith(".csv"))
            with archive.open(name) as raw:
                yield io.TextIOWrapper(raw, encoding="utf-8-sig", errors="replace", newline="")
    else:
        with path.open(encoding="utf-8-sig", errors="replace", newline="") as handle:
            yield handle


def header_positions(header: list[str]) -> list[int]:
    index = {name: i for i, name in enumerate(header)}
    positions, missing = [], []
    for names in COLUMNS.values():
        found = next((index[n] for n in names if n in index), None)
        if found is None:
            missing.append(names[0])
        positions.append(found)
    if missing:
        raise ValueError(f"file is missing columns: {', '.join(missing)}")
    return positions


def normalise_date(value: str) -> str:
    """'1/31/2025 12:00:00 AM' -> '2025-01-31'. Anything unexpected is left for SQL to reject."""
    parts = value.split(" ")[0].split("/")
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        return f"{parts[2]}-{parts[0]:0>2}-{parts[1]:0>2}"
    return value


def copy_to_staging(cur: psycopg.Cursor, path: Path) -> list[tuple[int, str, str]]:
    """Stream the file into the temp table. Returns rows too malformed to stage."""
    malformed = []
    with open_csv(path) as stream:
        reader = csv.reader(stream)
        header = next(reader, None)
        if header is None:
            raise ValueError(f"{path.name} is empty")
        positions = header_positions(header)
        date_position = positions[0]
        with cur.copy(f"COPY staging (line_no, {', '.join(COLUMNS)}) FROM STDIN") as copy:
            for line_no, row in enumerate(reader, start=2):
                if len(row) != len(header) or any("\x00" in v for v in row):
                    raw = json.dumps({"fields": [v.replace("\x00", "") for v in row]})
                    malformed.append((line_no, "malformed_line", raw))
                    continue
                row[date_position] = normalise_date(row[date_position])
                copy.write_row([line_no, *[row[i].strip() or None for i in positions]])
    return malformed


def detect_month(cur: psycopg.Cursor) -> date:
    """The month most rows belong to; stray rows from other months get rejected."""
    cur.execute("""SELECT date_trunc('month', flight_date::date)::date FROM staging
                   WHERE pg_input_is_valid(flight_date, 'date')
                   GROUP BY 1 ORDER BY count(*) DESC LIMIT 1""")
    row = cur.fetchone()
    if row is None:
        raise ValueError("no parseable flight dates in file")
    return row[0]


def load_file(conn: psycopg.Connection, path: Path, force: bool = False) -> dict:
    path = Path(path)
    digest = sha256(path)
    started = time.perf_counter()
    with conn.transaction(), conn.cursor() as cur:
        # Serialises concurrent loaders; released automatically at commit or rollback.
        cur.execute("SELECT pg_advisory_xact_lock(hashtext('flightdelay.load'))")
        cur.execute("SELECT source_month FROM load_log WHERE sha256 = %s", [digest])
        seen = cur.fetchone()
        if seen and not force:
            return {"month": str(seen[0]), "skipped": True}

        columns = ", ".join(f"{c} text" for c in COLUMNS)
        cur.execute("DROP TABLE IF EXISTS staging")
        cur.execute(f"CREATE TEMP TABLE staging (line_no int, {columns}, reason text, "
                    "duplicate boolean NOT NULL DEFAULT false) ON COMMIT DROP")
        malformed = copy_to_staging(cur, path)
        month = detect_month(cur)
        params = {"month": month}
        cur.execute(f"UPDATE staging SET reason = {REASON} WHERE ({REASON}) IS NOT NULL", params)
        # Duplicate natural key: keep the first line in the file.
        cur.execute("""
            UPDATE staging s SET duplicate = true FROM (
                SELECT line_no, row_number() OVER (
                    PARTITION BY flight_date::date, airline, flight_number::int, origin_id::int,
                                 dest_id::int, crs_dep::int ORDER BY line_no) AS n
                FROM staging WHERE reason IS NULL) d
            WHERE s.line_no = d.line_no AND d.n > 1""")

        cur.executemany(
            "INSERT INTO airlines VALUES (%s, %s) ON CONFLICT (airline_code) DO UPDATE SET name = EXCLUDED.name",
            list(AIRLINES.items()))
        cur.execute("""INSERT INTO airlines
                       SELECT DISTINCT airline, airline FROM staging WHERE reason IS NULL
                       ON CONFLICT DO NOTHING""")
        cur.execute("""
            INSERT INTO airports (airport_id, code, city, state)
            SELECT DISTINCT ON (id) id, code, city, state FROM (
                SELECT origin_id::int AS id, origin AS code, origin_city AS city, origin_state AS state
                FROM staging WHERE reason IS NULL
                UNION ALL
                SELECT dest_id::int, dest, dest_city, dest_state FROM staging WHERE reason IS NULL) a
            ORDER BY id
            ON CONFLICT (airport_id) DO UPDATE
                SET code = EXCLUDED.code, city = EXCLUDED.city, state = EXCLUDED.state""")

        cur.execute("DELETE FROM flights WHERE source_month = %(month)s", params)
        cur.execute(INSERT_FLIGHTS, params)
        loaded = cur.rowcount

        cur.execute("DELETE FROM rejected_rows WHERE source_month = %(month)s", params)
        cur.execute("""
            INSERT INTO rejected_rows
            SELECT %(month)s, line_no, coalesce(reason, 'duplicate_key'),
                   to_jsonb(s) - 'line_no' - 'reason' - 'duplicate'
            FROM staging s WHERE reason IS NOT NULL OR duplicate""", params)
        cur.executemany("INSERT INTO rejected_rows VALUES (%s, %s, %s, %s::jsonb)",
                        [(month, *row) for row in malformed])

        cur.execute("SELECT count(*), count(*) FILTER (WHERE duplicate) FROM staging")
        staged, duplicates = cur.fetchone()
        cur.execute("SELECT coalesce(reason, 'duplicate_key'), count(*) FROM staging "
                    "WHERE reason IS NOT NULL OR duplicate GROUP BY 1")
        reasons = Counter(dict(cur.fetchall()))
        if malformed:
            reasons["malformed_line"] += len(malformed)
        rows_read = staged + len(malformed)
        rejected = rows_read - loaded - duplicates
        # A file that is mostly garbage should not replace a good month.
        if loaded == 0 or rejected > 0.05 * rows_read:
            raise ValueError(f"{path.name}: {rejected} of {rows_read} rows rejected "
                             f"{dict(reasons)}; nothing changed")

        cur.execute("""
            INSERT INTO load_log (source_month, source_file, sha256, rows_read, rows_loaded,
                                  rows_rejected, rows_duplicate)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (source_month) DO UPDATE SET source_file = EXCLUDED.source_file,
                sha256 = EXCLUDED.sha256, rows_read = EXCLUDED.rows_read,
                rows_loaded = EXCLUDED.rows_loaded, rows_rejected = EXCLUDED.rows_rejected,
                rows_duplicate = EXCLUDED.rows_duplicate, loaded_at = now()""",
                    [month, path.name, digest, rows_read, loaded, rejected, duplicates])
    return {"month": str(month), "skipped": False, "read": rows_read, "loaded": loaded,
            "rejected": rejected, "duplicates": duplicates, "reasons": dict(reasons),
            "seconds": round(time.perf_counter() - started, 1)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--force", action="store_true", help="reload even if the file is unchanged")
    args = parser.parse_args()
    with db.connect(autocommit=True) as conn:
        conn.execute(db.SCHEMA.read_text())
        for path in args.files:
            print(json.dumps(load_file(conn, path, force=args.force)), flush=True)
        conn.execute("VACUUM (ANALYZE)")


if __name__ == "__main__":
    main()
