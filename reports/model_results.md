# Model results

Trained on 2025-02 to 2025-09 (1,999,998 rows), tested on 2025-10 to 2025-12.

| Model | ROC AUC | PR AUC | Brier | Log loss | Late rate in top 10% | Mean predicted |
|---|---:|---:|---:|---:|---:|---:|
| constant_rate | 0.5000 | 0.2253 | 0.1746 | 0.5336 | 15.6% | 22.6% |
| historical_lookup | 0.6361 | 0.3182 | 0.1679 | 0.5137 | 36.5% | 22.2% |
| gradient_boosting | 0.6462 | 0.3293 | 0.1692 | 0.5163 | 38.3% | 23.4% |

Validation month 2025-09 log loss: lookup 0.4411, model 0.4493. The API serves **historical_lookup** (lower validation log loss).

Actual late rate in the test period: 22.5% of 1,728,790 flights.

## By test month

| Month | Late rate | Lookup AUC | Model AUC | Lookup Brier | Model Brier |
|---|---:|---:|---:|---:|---:|
| 2025-10 | 20.3% | 0.6572 | 0.6681 | 0.1544 | 0.1560 |
| 2025-11 | 20.6% | 0.6334 | 0.6472 | 0.1582 | 0.1600 |
| 2025-12 | 26.8% | 0.6217 | 0.6290 | 0.1914 | 0.1920 |

## Calibration (test deciles)

| Mean predicted | Actual |
|---:|---:|
| 5.8% | 8.0% |
| 9.3% | 12.6% |
| 12.4% | 15.8% |
| 15.5% | 18.2% |
| 18.9% | 21.0% |
| 22.7% | 24.1% |
| 27.1% | 26.2% |
| 32.6% | 29.2% |
| 39.5% | 32.0% |
| 50.6% | 38.3% |
