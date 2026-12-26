from datetime import date, time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from flightdelay import train as training
from flightdelay.api import create_app
from flightdelay.features import FEATURES, fit_stats, transform

SMALL = [{"max_iter": 10, "max_leaf_nodes": 7}]


def test_split_is_chronological():
    months = [f"2025-{m:02d}-01" for m in range(1, 13)]
    fitting, validation, test = training.split_months(months, 3)
    assert max(fitting) < validation < min(test)
    assert months[0] not in fitting and len(test) == 3
    with pytest.raises(ValueError):
        training.split_months(months[:5], 3)


def test_no_leakage_from_the_month_being_encoded_or_later(synthetic):
    """Flipping outcomes from month 3 onward must not change month 3's features."""
    changed = synthetic.copy()
    later = changed["source_month"] >= "2025-03-01"
    changed.loc[later, "late"] = 1 - changed.loc[later, "late"]
    before, _ = training.training_matrix(synthetic, ["2025-03-01"], 10_000)
    after, _ = training.training_matrix(changed, ["2025-03-01"], 10_000)
    np.testing.assert_array_equal(before, after)


def test_inputs_exclude_outcomes(synthetic):
    assert not [f for f in FEATURES if "delay" in f or "actual" in f]
    stats = fit_stats(synthetic)
    rows = synthetic.head(5)
    np.testing.assert_array_equal(transform(rows, stats), transform(rows.drop(columns="late"), stats))


@pytest.fixture(scope="module")
def bundle(synthetic):
    return training.train(synthetic, test_months=2, candidates=SMALL)[0]


def request(**changes):
    body = {"airline": "aa", "origin": "aus", "destination": "DFW", "flight_number": 1,
            "flight_date": str(date(2025, 8, 1)), "scheduled_departure": str(time(17, 0)),
            "scheduled_arrival": "18:00"}
    return body | changes


def test_champion_is_the_better_validation_score(synthetic):
    built, report = training.train(synthetic, test_months=2, candidates=SMALL)
    scores = report["validation_log_loss"]
    assert built["champion"] == min(scores, key=scores.get)


def test_api(bundle):
    with TestClient(create_app(bundle)) as client:
        assert client.get("/health").status_code == 200
        answer = client.post("/predict", json=request()).json()
        assert 0 <= answer["late_probability"] <= 1
        assert answer["late_probability"] == answer["scores"][answer["served_by"]]
        assert answer["warnings"] == []
        assert client.post("/predict", json=request(origin="ZZZ")).status_code == 422
        assert client.post("/predict", json=request(dep_delay=30)).status_code == 422
        assert client.post("/predict", json=request(scheduled_departure="25:00")).status_code == 422
        assert client.post("/predict", json=request(flight_date="2025-01-05")).json()["warnings"]


def test_api_without_model(monkeypatch):
    def missing():
        raise FileNotFoundError
    monkeypatch.setattr("flightdelay.api.load_bundle", missing)
    with TestClient(create_app()) as client:
        assert client.get("/health").status_code == 503
        assert client.post("/predict", json=request()).status_code == 503
