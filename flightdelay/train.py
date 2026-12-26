"""Train the late-arrival model on earlier months and test it on later ones.

    python -m flightdelay.train

Target: arrival 15+ minutes late, among flights that were neither cancelled nor diverted.
"""
import argparse
import json
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss, roc_auc_score

from . import config, db
from .features import FEATURES, add_time_columns, fit_stats, lookup, transform

QUERY = """
COPY (SELECT f.flight_date, f.source_month, f.airline_code AS airline, f.flight_number,
             o.code AS origin, d.code AS dest, f.crs_dep_time, f.crs_arr_time,
             f.crs_elapsed_min AS crs_elapsed, f.distance_miles AS distance,
             (f.arr_delay_min >= 15)::int AS late
      FROM flights f
      JOIN airports o ON o.airport_id = f.origin_airport_id
      JOIN airports d ON d.airport_id = f.dest_airport_id
      WHERE NOT f.cancelled AND NOT f.diverted AND f.arr_delay_min IS NOT NULL
      ORDER BY f.flight_date, f.flight_id)
TO STDOUT WITH (FORMAT csv, HEADER true)
"""
CANDIDATES = [
    {"learning_rate": 0.05, "max_iter": 150, "max_leaf_nodes": 15, "min_samples_leaf": 500},
    {"learning_rate": 0.05, "max_iter": 200, "max_leaf_nodes": 31, "min_samples_leaf": 1000},
    {"learning_rate": 0.1, "max_iter": 150, "max_leaf_nodes": 63, "min_samples_leaf": 2000},
]


def read_flights(conn) -> pd.DataFrame:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "flights.csv"
        with path.open("wb") as out, conn.cursor() as cur, cur.copy(QUERY) as copy:
            for block in copy:
                out.write(block)
        frame = pd.read_csv(path, dtype={
            "airline": "category", "origin": "category", "dest": "category", "source_month": "category",
            "flight_date": "category", "flight_number": "int32", "crs_dep_time": "int16",
            "crs_arr_time": "int16", "crs_elapsed": "float32", "distance": "int16", "late": "int8"})
    frame["source_month"] = frame["source_month"].astype(str)
    frame["flight_date"] = pd.to_datetime(frame["flight_date"].astype(str))
    return add_time_columns(frame)


def split_months(months: list[str], test_months: int) -> tuple[list[str], str, list[str]]:
    """(fitting months, validation month, test months). The first month is history only."""
    months = sorted(months)
    if len(months) < test_months + 3:
        raise ValueError(f"need at least {test_months + 3} months, found {len(months)}")
    test = months[-test_months:]
    validation = months[-test_months - 1]
    return months[1:-test_months - 1], validation, test


def training_matrix(frame: pd.DataFrame, months: list[str], max_rows: int, seed: int = 0):
    """Each month is encoded with rates from strictly earlier months."""
    total = frame["source_month"].isin(months).sum()
    share = min(1.0, max_rows / total)
    matrices, labels = [], []
    for month in months:
        stats = fit_stats(frame[frame["source_month"] < month])
        rows = frame[frame["source_month"] == month]
        if share < 1:
            rows = rows.sample(frac=share, random_state=seed)
        matrices.append(transform(rows, stats))
        labels.append(rows["late"].to_numpy())
    return np.concatenate(matrices), np.concatenate(labels)


def fit(X, y, params: dict) -> HistGradientBoostingClassifier:
    mask = [name == "airline_id" for name in FEATURES]
    model = HistGradientBoostingClassifier(categorical_features=mask, early_stopping=False,
                                           random_state=0, **params)
    return model.fit(X, y)


def metrics(y: np.ndarray, p: np.ndarray) -> dict:
    top = np.argsort(-p, kind="stable")[: max(1, len(p) // 10)]
    return {
        "rows": int(len(y)), "late_rate": float(y.mean()), "mean_predicted": float(p.mean()),
        # A constant prediction cannot rank anything, so AUC is 0.5 by definition.
        "roc_auc": float(roc_auc_score(y, p)), "pr_auc": float(average_precision_score(y, p)),
        "brier": float(brier_score_loss(y, p)), "log_loss": float(log_loss(y, p, labels=[0, 1])),
        "late_rate_in_top_10pct": float(y[top].mean()),
    }


def calibration(y: np.ndarray, p: np.ndarray) -> list[dict]:
    order = np.argsort(p, kind="stable")
    return [{"mean_predicted": float(p[i].mean()), "actual": float(y[i].mean()), "rows": int(len(i))}
            for i in np.array_split(order, 10) if len(i)]


def train(frame: pd.DataFrame, test_months: int = 3, max_rows: int = 2_000_000,
          candidates: list[dict] = CANDIDATES) -> tuple[dict, dict]:
    fit_months, validation, test = split_months(frame["source_month"].unique().tolist(), test_months)

    X, y = training_matrix(frame, fit_months, max_rows)
    valid = frame[frame["source_month"] == validation]
    X_valid = transform(valid, fit_stats(frame[frame["source_month"] < validation]))
    y_valid = valid["late"].to_numpy()
    baseline = lookup(valid, fit_stats(frame[frame["source_month"] < validation]), "airline_origin_hour")[0]
    baseline_validation = float(log_loss(y_valid, baseline, labels=[0, 1]))
    search = []
    for params in candidates:
        started = time.perf_counter()
        score = log_loss(y_valid, fit(X, y, params).predict_proba(X_valid)[:, 1], labels=[0, 1])
        search.append({**params, "validation_log_loss": float(score),
                       "seconds": round(time.perf_counter() - started, 1)})
        print(search[-1], flush=True)
    best = min(range(len(search)), key=lambda i: search[i]["validation_log_loss"])
    del X, y, X_valid

    # Refit on everything before the test period.
    final_months = fit_months + [validation]
    X, y = training_matrix(frame, final_months, max_rows)
    model = fit(X, y, candidates[best])

    # Rates are frozen at the end of training, exactly as the API will serve them.
    history = frame[frame["source_month"] < test[0]]
    stats = fit_stats(history)
    held_out = frame[frame["source_month"].isin(test)]
    y_test = held_out["late"].to_numpy()
    predictions = {
        "constant_rate": np.full(len(y_test), y.mean()),
        "historical_lookup": lookup(held_out, stats, "airline_origin_hour")[0],
        "gradient_boosting": model.predict_proba(transform(held_out, stats))[:, 1],
    }
    report = {
        "history_only_month": sorted(frame["source_month"].unique())[0],
        "training_months": final_months, "validation_month": validation, "test_months": test,
        "training_rows_used": int(len(y)), "search": search, "chosen": candidates[best],
        "validation_log_loss": {"historical_lookup": baseline_validation,
                                "gradient_boosting": search[best]["validation_log_loss"]},
        "test": {name: metrics(y_test, p) for name, p in predictions.items()},
        "test_by_month": {
            month: {name: metrics(y_test[mask], p[mask]) for name, p in predictions.items()}
            for month in test for mask in [(held_out["source_month"] == month).to_numpy()]},
        "calibration": calibration(y_test, predictions["gradient_boosting"]),
    }
    # Champion is chosen on the validation month only, so the test months never steer it.
    scores = report["validation_log_loss"]
    champion = min(scores, key=scores.get)
    report["champion"] = champion
    routes = history.groupby(["origin", "dest"], observed=True)[["distance", "crs_elapsed"]].median()
    bundle = {
        "model": model, "stats": stats, "champion": champion,
        "routes": {(str(o), str(d)): (float(r.distance), float(r.crs_elapsed)) for (o, d), r in routes.iterrows()},
        "airlines": sorted(history["airline"].astype(str).unique()),
        "metadata": {"trained_at": datetime.now(UTC).isoformat(timespec="seconds"),
                     "history_through": str(history["flight_date"].max().date()),
                     "sklearn_version": sklearn.__version__, "features": FEATURES,
                     "model_version": f"hgb-{final_months[-1][:7]}"},
    }
    return bundle, report


def write_report(report: dict) -> None:
    config.REPORT_DIR.mkdir(parents=True, exist_ok=True)
    (config.REPORT_DIR / "model_metrics.json").write_text(json.dumps(report, indent=2))
    short = lambda m: m[:7]  # noqa: E731
    lines = ["# Model results", "",
             f"Trained on {short(report['training_months'][0])} to {short(report['training_months'][-1])} "
             f"({report['training_rows_used']:,} rows), tested on {short(report['test_months'][0])} to "
             f"{short(report['test_months'][-1])}.", "",
             "| Model | ROC AUC | PR AUC | Brier | Log loss | Late rate in top 10% | Mean predicted |",
             "|---|---:|---:|---:|---:|---:|---:|"]
    for name, m in report["test"].items():
        lines.append(f"| {name} | {m['roc_auc']:.4f} | {m['pr_auc']:.4f} | {m['brier']:.4f} | "
                     f"{m['log_loss']:.4f} | {m['late_rate_in_top_10pct']:.1%} | {m['mean_predicted']:.1%} |")
    any_model = report["test"]["gradient_boosting"]
    valid = report["validation_log_loss"]
    lines += ["", f"Validation month {short(report['validation_month'])} log loss: lookup "
              f"{valid['historical_lookup']:.4f}, model {valid['gradient_boosting']:.4f}. "
              f"The API serves **{report['champion']}** (lower validation log loss)."]
    lines += ["", f"Actual late rate in the test period: {any_model['late_rate']:.1%} "
              f"of {any_model['rows']:,} flights.", "", "## By test month", "",
              "| Month | Late rate | Lookup AUC | Model AUC | Lookup Brier | Model Brier |",
              "|---|---:|---:|---:|---:|---:|"]
    for month, r in report["test_by_month"].items():
        a, b = r["historical_lookup"], r["gradient_boosting"]
        lines.append(f"| {short(month)} | {b['late_rate']:.1%} | {a['roc_auc']:.4f} | {b['roc_auc']:.4f} | "
                     f"{a['brier']:.4f} | {b['brier']:.4f} |")
    lines += ["", "## Calibration (test deciles)", "", "| Mean predicted | Actual |", "|---:|---:|"]
    lines += [f"| {c['mean_predicted']:.1%} | {c['actual']:.1%} |" for c in report["calibration"]]
    (config.REPORT_DIR / "model_results.md").write_text("\n".join(lines) + "\n")


def save(bundle: dict, path: Path = config.MODEL_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    joblib.dump(bundle, temporary, compress=3)
    temporary.replace(path)  # the API never sees a half-written model


def run(test_months: int = 3, max_rows: int = 2_000_000, candidates: list[dict] = CANDIDATES) -> dict:
    with db.connect() as conn:
        frame = read_flights(conn)
    bundle, report = train(frame, test_months, max_rows, candidates)
    write_report(report)
    save(bundle)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-months", type=int, default=3)
    parser.add_argument("--max-train-rows", type=int, default=2_000_000)
    args = parser.parse_args()
    run(args.test_months, args.max_train_rows)
    print((config.REPORT_DIR / "model_results.md").read_text())


if __name__ == "__main__":
    main()
