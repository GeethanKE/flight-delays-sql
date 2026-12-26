import csv
import os
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg
import pytest

from flightdelay import db
from flightdelay.features import add_time_columns
from flightdelay.load import COLUMNS

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "data" / "sample" / "flights_sample.csv"
# Tests DROP every table, so they never use DATABASE_URL.
TEST_URL = os.getenv("TEST_DATABASE_URL", "postgresql://flights:flights@localhost:5432/flights_test")
HEADER = [names[0] for names in COLUMNS.values()]


@pytest.fixture
def conn():
    try:
        connection = db.connect(TEST_URL, autocommit=True, connect_timeout=3)
    except psycopg.OperationalError as error:
        if os.getenv("CI"):
            raise
        pytest.skip(f"no test database: {error}")
    connection.execute("DROP TABLE IF EXISTS flights, airports, airlines, load_log, rejected_rows CASCADE")
    connection.execute(db.SCHEMA.read_text())
    yield connection
    connection.close()


def row(**changes) -> dict:
    base = dict(zip(HEADER, [
        "2025-03-01", "AA", "100", "N1", "10423", "AUS", "Austin, TX", "TX", "11298", "DFW",
        "Dallas/Fort Worth, TX", "TX", "0900", "1005", "65.00", "190.00", "0.00", "5.00", "0.00", "",
        "0.00", "", "", "", "", ""], strict=True))
    base.update(changes)
    return base


@pytest.fixture
def write_csv(tmp_path):
    def write(rows, name="flights.csv", header=HEADER, extra_lines=()):
        path = tmp_path / name
        with path.open("w", newline="") as out:
            writer = csv.writer(out)
            writer.writerow(header)
            writer.writerows([list(r.values()) for r in rows])
            for line in extra_lines:
                out.write(line + "\n")
        return path
    return write


@pytest.fixture(scope="session")
def synthetic():
    """Seven months of made-up flights, used only to exercise the code."""
    rng = np.random.default_rng(0)
    frames = []
    for month in range(1, 8):
        n = 600
        hour = rng.integers(6, 22, n)
        frames.append(pd.DataFrame({
            "flight_date": pd.to_datetime(f"2025-{month:02d}-01") + pd.to_timedelta(rng.integers(0, 28, n), "D"),
            "source_month": f"2025-{month:02d}-01",
            "airline": rng.choice(["AA", "WN"], n), "flight_number": rng.integers(1, 20, n),
            "origin": "AUS", "dest": rng.choice(["DFW", "DEN"], n),
            "crs_dep_time": hour * 100, "crs_arr_time": (hour + 1) * 100,
            "crs_elapsed": 60.0, "distance": 200,
            "late": (rng.random(n) < (hour - 5) / 40).astype("int8")}))
    return add_time_columns(pd.concat(frames, ignore_index=True))
