# Study guide

## Path of the data
1. `download.py`: writes to `.part`, checks the zip, then renames, so a partial file never looks complete.
2. `load.py`: streams the CSV into a temporary all-text table with COPY, labels bad rows in SQL,
   numbers duplicates with `row_number()`, upserts airports and airlines, replaces the month.
3. `sql/schema.sql`: constraints are the last line of defence if the loader has a bug.
4. `features.py`: `fit_stats(history)` counts late flights per group; `transform` looks them up.
5. `train.py`: chronological split, baselines, selection on validation, final test.
6. `predict.py` and `api.py`: reuse `transform`, so training and serving compute features the same way.
7. `update.py`: works out which months are missing and runs the above.
`bench.py` times queries; `sample.py` cuts the sample.

## SQL worth explaining
- **CTE:** `WITH monthly AS (...)` names an aggregation before ranking it.
- **`rank` vs `dense_rank` vs `row_number`:** ties skip numbers, ties do not skip, no ties.
- **`lag`:** previous row in the partition, used for month-on-month change and inbound delay.
- **Frames:** `ROWS BETWEEN 30 PRECEDING AND 1 PRECEDING` excludes the current flight. ROWS counts
  rows, not days, so the "7-day" average in query 04 assumes no missing days.
- **`sum(sum) OVER ()`:** a total across groups without a second query.

## Likely interview questions
**Why can the loader be rerun?** One transaction per month, delete then insert, checksum skip,
advisory lock. A failure rolls everything back.

**Why stage as text?** A bad value in a typed column would abort the whole COPY with no reason per row.

**Why did the indexes not help the monthly ranking?** It reads nearly every row; a sequential scan
is cheaper than visiting the table through an index.

**Why column order (origin, date)?** Equality column first, range column second.

**Unique constraint vs index?** The constraint creates a B-tree. Its leading column is the date.

**What is leakage here?** Using something unknown before departure (departure delay, delay cause),
or a historical rate that includes the row being predicted or later months. A test flips later
outcomes and checks that earlier features do not change.

**Why not a random split?** Flights on the same day share weather and disruption, and production
always predicts the future.

**What is smoothing?** `(late + 50 * prior) / (n + 50)`: a group with 2 flights stays near average.

**AUC vs log loss?** AUC measures ordering only. Log loss and Brier also punish wrong probability
levels. That is why boosting can win on one and lose on the other.

**Why did boosting not win?** Observed: it overpredicts, and September and the test period differ in
late rate. Untested guess: the group-size features are much smaller while training (early months
have little history) than when serving. Dropping them on validation did not close the gap.

**Why ship a lookup table?** It had lower validation log loss, is explainable and is cheap.

**What next?** Weather forecasts as of prediction time, two or more years for seasonality, rolling
monthly backtests, calibration on recent data, airport congestion from the published schedule.

**How would you scale?** Partition `flights` by month (replacing a month becomes a partition swap),
precompute summaries, and move training off the database host.

**What went wrong while building it?**
- The container API crashed because `pyarrow` was on the host but not in `requirements.txt`.
- A forced reload doubled table bloat and a later training query ran out of disk. `VACUUM FULL`
  reclaimed space; loads now end with `VACUUM` so dead rows can be reused. Keep spare disk.
- The first save rule peeked at the test set. It now uses validation.
