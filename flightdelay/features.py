"""Features available before departure, shared by training and the API.

Scheduled facts (airline, airports, times, distance) plus late rates computed
from EARLIER months only. Actual times, delays, delay causes and tail-number
inbound delays are never used as inputs.
"""
import numpy as np
import pandas as pd

# Historical late-rate tables: name -> key columns.
KEYS = {
    "airline": ["airline"],
    "origin": ["origin"],
    "dest": ["dest"],
    "route": ["origin", "dest"],
    "origin_hour": ["origin", "dep_hour"],
    "dest_hour": ["dest", "arr_hour"],
    "airline_origin_hour": ["airline", "origin", "dep_hour"],
    "flight": ["airline", "flight_number", "origin", "dest"],
}
SMOOTHING = 50  # pseudo-observations pulling thin groups toward the overall rate
COUNTED = ("route", "flight", "airline_origin_hour")
AIRLINE_CODES = ["9E", "AA", "AS", "B6", "DL", "F9", "G4", "HA", "MQ", "NK", "OH", "OO", "UA", "WN", "YX"]
FEATURES = (["airline_id", "day_of_week", "dep_minutes", "arr_minutes", "distance", "crs_elapsed"]
            + [f"{name}_rate" for name in KEYS] + [f"{name}_log_n" for name in COUNTED])


def add_time_columns(frame: pd.DataFrame) -> pd.DataFrame:
    frame["dep_hour"] = (frame["crs_dep_time"] // 100 % 24).astype("int8")
    frame["arr_hour"] = (frame["crs_arr_time"] // 100 % 24).astype("int8")
    return frame


def fit_stats(history: pd.DataFrame) -> dict:
    """Count flights and late arrivals per key. `history` needs a boolean `late` column."""
    if history.empty:
        raise ValueError("no history to compute rates from")
    stats = {"prior": float(history["late"].mean())}
    for name, keys in KEYS.items():
        table = history.groupby(keys, observed=True, sort=False)["late"].agg(["size", "sum"])
        stats[name] = table.astype("int32").sort_index()
    return stats


def lookup(frame: pd.DataFrame, stats: dict, name: str) -> tuple[np.ndarray, np.ndarray]:
    """Smoothed late rate and group size for each row; unseen keys get the overall rate."""
    keys, table = KEYS[name], stats[name]
    if len(keys) == 1:
        index = pd.Index(frame[keys[0]].to_numpy())
    else:
        index = pd.MultiIndex.from_arrays([frame[k].to_numpy() for k in keys])
    position = table.index.get_indexer(index)
    found = position >= 0
    n = np.where(found, table["size"].to_numpy()[position], 0)
    late = np.where(found, table["sum"].to_numpy()[position], 0)
    return (late + SMOOTHING * stats["prior"]) / (n + SMOOTHING), n


def transform(frame: pd.DataFrame, stats: dict) -> np.ndarray:
    columns = {
        "airline_id": pd.Categorical(frame["airline"], categories=AIRLINE_CODES).codes,
        "day_of_week": pd.to_datetime(frame["flight_date"]).dt.dayofweek,
        "dep_minutes": frame["crs_dep_time"] // 100 * 60 + frame["crs_dep_time"] % 100,
        "arr_minutes": frame["crs_arr_time"] // 100 * 60 + frame["crs_arr_time"] % 100,
        "distance": frame["distance"],
        "crs_elapsed": frame["crs_elapsed"],
    }
    for name in KEYS:
        rate, n = lookup(frame, stats, name)
        columns[f"{name}_rate"] = rate
        if name in COUNTED:
            columns[f"{name}_log_n"] = np.log1p(n)
    matrix = np.empty((len(frame), len(FEATURES)), dtype="float32")
    for i, name in enumerate(FEATURES):
        matrix[:, i] = np.asarray(columns[name], dtype="float32")
    matrix[matrix[:, 0] < 0, 0] = np.nan  # unknown airline
    return matrix
