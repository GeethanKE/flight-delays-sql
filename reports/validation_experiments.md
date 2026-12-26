# Validation-only experiments (September 2025)

Run once, after the first test evaluation, to understand why boosting lost to the lookup on
log loss. October-December was not loaded. Training matrices were capped at 1,200,000 rows,
so these numbers are not directly comparable with the main run. The script was throwaway and
is not in the repository.

| Variant | Log loss | ROC AUC | Mean predicted |
|---|---:|---:|---:|
| Historical lookup | 0.4411 | 0.6576 | 22.9% |
| Logistic regression on historical-rate logits | 0.4585 | 0.6746 | 26.9% |
| Gradient boosting without group-size features | 0.4510 | 0.6733 | 25.6% |
| Gradient boosting trained from April | 0.4513 | 0.6734 | 25.6% |

Actual late rate in September: 16.6%. Every variant ranked better than the lookup and
overpredicted more. None was adopted.
