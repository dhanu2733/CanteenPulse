# Machine Learning Model Report

Population: **demo + real rows** · generated from the live database.

Produced by `data_science/evaluation/report.py`; numbers are measured on a
chronological hold-out split, never on training data.

## 1. Queue remaining-wait regression

Target: `queue_observations.remaining_wait_seconds` (a forward wait measured for that
snapshot). Features: queue length, active counters, available staff, recent average
service time, order complexity factor, meal-period index, weekday, hour of day.

- Training samples: **541** (train 432, test 109); required minimum 30.
- Split: chronological 80/20 (test set is strictly later in time).

| model | n_test | MAE (seconds) | RMSE (seconds) | R² |
|---|---|---|---|---|
| historical_mean_baseline | 109 | 73.59 | 91.18 | -0.2486 |
| linear_regression | 109 | 41.55 | 48.83 | 0.6419 |
| decision_tree_cart | 109 | 54.07 | 70.1 | 0.2621 |

- Selected model: **linear_regression**
- Beat baseline: **True** · serving version: `20261202T174355Z`
- linear_regression beat the historical-mean baseline on MAE and is now serving predictions.

### Serving state

- Active model: `linear_regression` version `20261202T174355Z` (fallback: False).
- Labelled observations available: 541.
- Fallback method: not used while a trained artefact is available.

## 2. Crowd-level classification

- Samples: **541**; class counts: {'low': 357, 'moderate': 181, 'high': 3}.
- Label provenance: Derived from queue_observations.remaining_wait_seconds using the documented threshold rule; no hand-authored crowd labels exist.

| classifier | accuracy | precision_macro | recall_macro | f1_macro |
|---|---|---|---|---|
| knn | 0.7982 | 0.7224 | 0.8206 | 0.7416 |
| decision_tree_classifier | 0.8165 | 0.7369 | 0.832 | 0.7597 |
| logistic_regression | 0.8073 | 0.7359 | 0.8444 | 0.756 |

- Note: Labels come from the measured-wait thresholds, so a high score means the model reproduces that rule from queue conditions — not that it predicts a pareto-optimal human judgement of crowding.

## 3. Operating-pattern clustering (K-means)

- Algorithm: KMeans (k-means++, n_init=10, random_state=42); k = 3; silhouette = 0.2662.

| cluster | profiles | mean_queue | mean_wait_min | hours |
|---|---|---|---|---|
| quiet | 22 | 9.76 | 3.11 | 2,3,4,6,8,10 |
| normal | 24 | 16.69 | 4.81 | 2,3,4,6,7,8 |
| peak | 27 | 13.43 | 4.89 | 11,12,13,14,15,17 |

## 4. Meal-demand forecasting

- Model version: `20261202T174356Z`; series trained: **12** of 32.
- One model per (food item, meal period); features are lag-1, lag-2, 3-day and 7-day
  rolling means plus weekday/weekend flags.

| item | meal_period | status | series_rows | MAE (portions) | R² |
|---|---|---|---|---|---|
| 1 | breakfast | insufficient_data | 0 |  |  |
| 1 | lunch | trained | 52 | 9.31 | 0.4799 |
| 1 | snack | insufficient_data | 0 |  |  |
| 1 | dinner | trained | 52 | 9.14 | 0.1907 |
| 2 | breakfast | insufficient_data | 0 |  |  |
| 2 | lunch | baseline_kept | 52 | 6.44 | -0 |
| 2 | snack | insufficient_data | 0 |  |  |
| 2 | dinner | trained | 52 | 3.87 | 0.5127 |
| 3 | breakfast | insufficient_data | 0 |  |  |
| 3 | lunch | baseline_kept | 52 | 5.16 | -0.1194 |
| 3 | snack | insufficient_data | 0 |  |  |
| 3 | dinner | baseline_kept | 52 | 6.3 | -0.2974 |
| 4 | breakfast | insufficient_data | 0 |  |  |
| 4 | lunch | trained | 52 | 5.06 | -0.4225 |
| 4 | snack | insufficient_data | 0 |  |  |
| 4 | dinner | trained | 52 | 2.78 | 0.6466 |
| 5 | breakfast | trained | 52 | 3.96 | 0.5214 |
| 5 | lunch | insufficient_data | 0 |  |  |
| 5 | snack | insufficient_data | 0 |  |  |
| 5 | dinner | insufficient_data | 0 |  |  |
| 6 | breakfast | trained | 52 | 3.18 | 0.5115 |
| 6 | lunch | insufficient_data | 0 |  |  |
| 6 | snack | insufficient_data | 0 |  |  |
| 6 | dinner | insufficient_data | 0 |  |  |
| 7 | breakfast | insufficient_data | 0 |  |  |
| 7 | lunch | trained | 52 | 3.34 | 0.3044 |
| 7 | snack | baseline_kept | 52 | 2.35 | -0.1787 |
| 7 | dinner | insufficient_data | 0 |  |  |
| 8 | breakfast | trained | 52 | 5.54 | 0.3475 |
| 8 | lunch | trained | 52 | 6.95 | 0.3146 |
| 8 | snack | trained | 52 | 3.72 | 0.672 |
| 8 | dinner | trained | 52 | 7.03 | -0.3007 |

Stock-out days are counted separately (`stockout_days_last_14`) because recorded sales
understate true demand when an item runs out.

## 5. Rules that were followed

- Chronological train/test split for every time-dependent model.
- Preprocessing (scalers) fitted inside the pipeline on training rows only.
- A historical-mean baseline is always evaluated; a model is promoted only if it beats
  the baseline on the held-out test set.
- Artefacts store model version, training timestamp and metrics.
- Fallback is explicit (`is_fallback=true`), never disguised as a trained prediction.

## 6. Limitations

- Demo rows are synthetic. Metrics on demo data validate the pipeline, not the canteen.
- The dataset is small; test windows contain few observations and intervals are wide.
- Meal period and weekday enter as ordinal indices, which linear models approximate.
- Crowd labels are derived from measured waits, so classifier scores measure rule
  reproduction rather than an independent human crowd judgement.
- Retrain after collecting at least a few weeks of real records.

## 7. Reproduce

```bash
python scripts/train_models.py
python -m data_science.evaluation.report
```
