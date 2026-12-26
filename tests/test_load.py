import shutil
import zipfile

import psycopg
import pytest
from conftest import HEADER, ROOT, SAMPLE, row

from flightdelay.load import COLUMNS, load_file


def count(conn, table="flights"):
    return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def test_sample_loads_and_rerun_changes_nothing(conn):
    first = load_file(conn, SAMPLE)
    assert first["loaded"] == 1000 and first["rejected"] == 0
    assert load_file(conn, SAMPLE)["skipped"]
    assert load_file(conn, SAMPLE, force=True)["loaded"] == 1000
    assert count(conn) == 1000


def test_duplicates_bad_rows_and_missing_values(conn, write_csv):
    good = [row(Flight_Number_Reporting_Airline=str(i)) for i in range(1, 201)]
    good[0]["Tail_Number"] = ""
    good[1]["ArrDelay"] = ""  # missing outcome is kept as NULL, never filled in
    bad = [
        row(Flight_Number_Reporting_Airline="1"),                       # duplicate of good[0]
        row(Flight_Number_Reporting_Airline="901", FlightDate="2025-02-30"),
        row(Flight_Number_Reporting_Airline="902", CRSDepTime="2575"),
        row(Flight_Number_Reporting_Airline="903", Distance="abc"),
        row(Flight_Number_Reporting_Airline="904", ArrDelay="soon"),
        row(Flight_Number_Reporting_Airline="905", Dest="AUS", DestAirportID="10423"),
        row(Flight_Number_Reporting_Airline="906", Cancelled="1.00"),    # cancelled yet has an arrival
        row(Flight_Number_Reporting_Airline="907", FlightDate="2025-04-01"),
    ]
    result = load_file(conn, write_csv(good + bad, extra_lines=["too,few,fields"]))
    assert result["loaded"] == 200 and result["duplicates"] == 1 and result["rejected"] == 8
    assert result["reasons"] == {
        "duplicate_key": 1, "bad_date": 1, "bad_scheduled_departure": 1, "bad_distance": 1, "bad_number": 1,
        "same_origin_destination": 1, "cancelled_with_arrival": 1, "wrong_month": 1, "malformed_line": 1}
    assert count(conn, "rejected_rows") == 9
    assert conn.execute("SELECT count(*) FROM flights WHERE arr_delay_min IS NULL").fetchone()[0] == 1


def test_revised_file_replaces_the_month(conn, write_csv):
    load_file(conn, write_csv([row(), row(Flight_Number_Reporting_Airline="2")], name="a.csv"))
    load_file(conn, write_csv([row(ArrDelay="44.00")], name="b.csv"))
    assert conn.execute("SELECT flight_number, arr_delay_min FROM flights").fetchall() == [(100, 44)]
    assert count(conn, "load_log") == 1


def test_mostly_bad_file_leaves_existing_data_alone(conn, write_csv):
    load_file(conn, write_csv([row()], name="a.csv"))
    broken = write_csv([row(Flight_Number_Reporting_Airline="7")] + [row(Distance="x")] * 5, name="b.csv")
    with pytest.raises(ValueError, match="nothing changed"):
        load_file(conn, broken)
    assert conn.execute("SELECT flight_number FROM flights").fetchall() == [(100,)]


def test_missing_column_is_an_error(conn, write_csv):
    with pytest.raises(ValueError, match="missing columns"):
        load_file(conn, write_csv([row()], header=["nope", *HEADER[1:]]))


def test_custom_download_headers_and_zip(conn, write_csv, tmp_path):
    header = [names[1] for names in COLUMNS.values()]
    path = write_csv([row(FlightDate="3/1/2025 12:00:00 AM")], header=header)
    with zipfile.ZipFile(tmp_path / "month.zip", "w") as archive:
        archive.write(path, "T_ONTIME_REPORTING.csv")
    assert load_file(conn, tmp_path / "month.zip")["loaded"] == 1


def test_constraints_are_enforced_by_the_database(conn, write_csv):
    load_file(conn, write_csv([row()]))
    with pytest.raises(psycopg.errors.UniqueViolation):
        conn.execute("""INSERT INTO flights (flight_date, airline_code, flight_number, origin_airport_id,
            dest_airport_id, crs_dep_time, crs_arr_time, distance_miles, cancelled, diverted, source_month)
            SELECT flight_date, airline_code, flight_number, origin_airport_id, dest_airport_id, crs_dep_time,
            crs_arr_time, distance_miles, cancelled, diverted, source_month FROM flights""")
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        conn.execute("DELETE FROM airports")


@pytest.mark.parametrize("path", sorted((ROOT / "sql" / "analysis").glob("*.sql")), ids=lambda p: p.stem)
def test_analysis_queries_run(conn, tmp_path, path):
    shutil.copy(SAMPLE, tmp_path / "s.csv")
    load_file(conn, tmp_path / "s.csv")
    conn.execute(path.read_text()).fetchall()
