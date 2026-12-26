# Flight delays

PostgreSQL database of US domestic flights (all of 2025, 7,001,619 rows), analysis queries,
a model that estimates the chance of arriving 15+ minutes late, and a FastAPI service.

## Quick start (Docker)

```bash
docker compose up -d --build --wait db
docker compose run --rm job python -m flightdelay.update --start 2025-01 --mirror --retrain
docker compose up -d api
curl -X POST localhost:8000/predict -H 'content-type: application/json' -d \
 '{"airline":"WN","flight_number":1,"origin":"DAL","destination":"HOU",
   "flight_date":"2026-01-09","scheduled_departure":"17:30","scheduled_arrival":"18:40"}'
```

Allow about 4 GB of free memory and 15 GB of free disk (an estimate). API docs: `/docs`.
If port 5432 or 8000 is taken, set `DB_PORT` or `API_PORT`.

To try it in seconds with the bundled sample (no model, so `/predict` returns 503):

```bash
docker compose up -d --build --wait db
docker compose run --rm job python -m flightdelay.load data/sample/flights_sample.csv
```

## Local setup (Python 3.12, PostgreSQL 16)

```bash
createuser -s flights -P            # password: flights (or set DATABASE_URL)
createdb -O flights flights
createdb -O flights flights_test    # tests DROP tables here
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m flightdelay.download 2025-01 2025-12 --mirror
python -m flightdelay.load data/raw/ontime_2025-01.zip   # try one month
python -m flightdelay.load data/raw/ontime_*.zip         # then all
python -m flightdelay.bench         # creates indexes, times queries
python -m flightdelay.train
uvicorn flightdelay.api:app
pytest -q && ruff check .
psql -d flights -f sql/analysis/01_airline_monthly_rank.sql
```

## Updating

```bash
python -m flightdelay.update --retrain --refresh 2   # from BTS; re-fetches 2 recent months
```

It fetches newer months, stops at the first unpublished one, and replaces changed months.
Restart the API afterwards. It has not been run against the live BTS site (see below).

## Data source

The official files are at `transtats.bts.gov/PREZIP/`, which did not resolve where this was
built. The 2025 files came from a **third-party copy** in the GitHub repository
`muhemircftc/Sothwest-Airlines-2025-Operational-Analysis`, pinned to commit `1f8e6de` and
checked against SHA-256 values in `flightdelay/mirror_2025.json`. The checksums prove you get
the same bytes I used, not that they match BTS. January is a BTS custom download (different
column names); February to December are the standard monthly archives. `--mirror` selects this
copy. Without it, the downloader uses BTS. Airline names are typed in `reference.py`.

`data/sample/flights_sample.csv` is 1,000 randomly chosen real rows from January 2025.
Full data and models are ignored by Git.

## Design choices

- **One month = one transaction.** A load deletes and reinserts that month, so reruns do not
  duplicate rows and revisions (including deleted rows) are picked up. Unchanged files are
  skipped by checksum. An advisory lock stops two loaders running together.
- **Bad rows** go to `rejected_rows` with a reason. Duplicate key: first line wins. If more
  than 5% of a file is bad, nothing changes.
- **Missing values** stay NULL. Cancelled and diverted flights are kept in the database and
  left out of the model.
- **Natural key:** date, airline, flight number, origin, destination, scheduled departure.
- **Plain SQL files** for schema and analysis; no ORM or migration tool.
- **Model inputs:** airline, weekday, scheduled times, distance, scheduled duration, and late
  rates from earlier months only. No actual times, delay causes or inbound-aircraft delay.
- **Time split:** January is history only; February to August fit; September validates;
  the chosen settings are refit on February to September (2,000,000 sampled rows);
  October to December test. Historical rates are frozen at 30 September.
- **What the API serves:** whichever of the lookup table or boosted model has lower validation
  log loss. Currently the lookup. Both scores are returned.

## Results

### Load
7,001,619 rows read and loaded, 0 rejected, 0 duplicates, 352 airports, 14 airlines.
1.47% cancelled, 0.28% diverted, 12,501 rows without a tail number. The first load of
February to December took 16-21 s per month; a later forced reload took 27-40 s per month.

### Indexes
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

Queries 01-03 aggregate most of the table, so these indexes do not help them; the small
differences are noise or cache effects. Queries 04-07 select a small slice and gain 38x or
more. Each index costs disk space and load time. Full plans: `reports/query_plans.txt`.
Timings are from one single-CPU sandbox.

### Model (test: October-December 2025, 1,728,790 flights, 22.5% late)

| Predictor | ROC AUC | PR AUC | Brier | Log loss | Late rate in top 10% |
|---|---:|---:|---:|---:|---:|
| Constant rate | 0.5000 | 0.2253 | 0.1746 | 0.5336 | not meaningful |
| Historical lookup (airline, origin, hour) | 0.6361 | 0.3182 | 0.1679 | 0.5137 | 36.5% |
| Gradient boosting | 0.6462 | 0.3293 | 0.1692 | 0.5163 | 38.3% |

**Boosting does not clearly beat the simple lookup.** It ranks somewhat better and gives
slightly worse probabilities. On validation its log loss was also worse (0.4493 vs 0.4411).
Both are only modestly predictive: schedules and past rates cannot see weather or the day's
disruptions. Monthly detail and calibration: `reports/model_results.md`. Training took 252 s
on one CPU with a peak of 1,811 MB.

**Disclosure.** The first version decided whether to save the model using test log loss. After
seeing that result I changed the decision to use validation only, and ran a few validation-only
variants (`reports/validation_experiments.md`). Model settings did not change. The test months
have still been looked at, so treat a future untouched period as the real check.

## What was verified, and what was not

| Item | Status |
|---|---|
| Load, rerun, queries, benchmark, training, API | Run on the full year |
| 23 tests and lint | Pass |
| Mirror download | Run (one month re-downloaded into an empty folder) |
| Official BTS download | **Not run**: host not reachable. Tested against a local server only |
| Docker Compose | Ran with **locally built Ubuntu stand-ins** for `postgres:16` and `python:3.12-slim`; official images were unreachable. Loaded the sample twice and served a model copied in from the host |
| Download and training inside a container | **Not run** |
| GitHub Actions | **Never run** |
| Cloud deployment | **Not done** |

## Limitations

- One year of data: no month or holiday seasonality, and only three test months.
- No weather, air-traffic programmes or inbound-aircraft status.
- The model's history ends 30 September 2025. For flights today it is over a year old, and the
  API warns. Run the update to add newer months.
- BTS publishes months late, so the newest history is never very recent.
- Covers only airlines that report to BTS, on US domestic scheduled flights.
- New airlines need adding to `AIRLINE_CODES` and `reference.py`.
- An airport code moving to a new BTS airport ID would stop a load with a constraint error.
- The API has no authentication or rate limiting. Do not expose it publicly as is.
- `joblib` model files can run code when opened; load only your own.

See [STUDY.md](STUDY.md) and [docs/DEPLOY.md](docs/DEPLOY.md).
