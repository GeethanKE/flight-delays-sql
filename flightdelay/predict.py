"""Score one scheduled flight with a saved model bundle."""
from datetime import date, time
from pathlib import Path

import joblib
import pandas as pd

from . import config
from .features import add_time_columns, lookup, transform


class UnknownRoute(ValueError):
    pass


def load_bundle(path: Path | None = None) -> dict:
    # joblib files can execute code when loaded: only load files you trained yourself.
    return joblib.load(path or config.MODEL_PATH)


def predict(bundle: dict, *, airline: str, origin: str, destination: str, flight_date: date,
            scheduled_departure: time, scheduled_arrival: time, flight_number: int | None = None) -> dict:
    if airline not in bundle["airlines"]:
        raise UnknownRoute(f"no history for airline {airline}")
    route = bundle["routes"].get((origin, destination))
    if route is None:
        raise UnknownRoute(f"no history for route {origin}-{destination}")
    frame = add_time_columns(pd.DataFrame([{
        "airline": airline, "origin": origin, "dest": destination,
        "flight_number": flight_number or 0, "flight_date": pd.Timestamp(flight_date),
        "crs_dep_time": scheduled_departure.hour * 100 + scheduled_departure.minute,
        "crs_arr_time": scheduled_arrival.hour * 100 + scheduled_arrival.minute,
        "distance": route[0], "crs_elapsed": route[1]}]))
    stats = bundle["stats"]
    scores = {
        "gradient_boosting": float(bundle["model"].predict_proba(transform(frame, stats))[0, 1]),
        "historical_lookup": float(lookup(frame, stats, "airline_origin_hour")[0][0]),
    }
    warnings = []
    if flight_number is None or lookup(frame, stats, "flight")[1][0] == 0:
        warnings.append("no history for this flight number")
    history_through = date.fromisoformat(bundle["metadata"]["history_through"])
    if flight_date <= history_through:
        warnings.append("date falls inside the model's history; this is not a real forecast")
    elif (flight_date - history_through).days > 120:
        warnings.append("model history is more than 120 days older than the flight date")
    return {
        "late_probability": round(scores[bundle["champion"]], 4),
        "served_by": bundle["champion"],
        "scores": {name: round(value, 4) for name, value in scores.items()},
        "overall_late_rate": round(stats["prior"], 4),
        "similar_flights_in_history": int(lookup(frame, stats, "airline_origin_hour")[1][0]),
        "model_version": bundle["metadata"]["model_version"],
        "history_through": bundle["metadata"]["history_through"],
        "warnings": warnings,
    }
