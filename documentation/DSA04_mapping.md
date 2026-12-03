# CanteenPulse — DSA04 (Fundamentals of Data Science) mapping

Every row points at real, executable code in this repository — no topic is claimed without a file,
function or endpoint behind it. Metrics quoted here come from the demo dataset and are reproduced by
`python scripts/train_models.py` and `python -m data_science.evaluation.report`.

---

## Unit I — Introduction to Data Science

*Data retrieval → cleansing → integration → transformation → analysis → model development → presentation.*

| Topic | Where |
|---|---|
| Data retrieval from an operational database | `data_science/common.py::load_table`, `load_frames`; `backend/app/services/*_service.py` via SQLAlchemy |
| Cleansing (missing values, duplicates, range checks) | `data_science/preprocessing/cleaning.py::clean_queue_observations`, `clean_service_records` |
| Integration (joining sales + preparation + waste + items) | `cleaning.py::merge_sales_and_waste` |
| Transformation (time features, ratios, flags) | `cleaning.py::add_time_features`; `ml_service.feature_vector` |
| Analysis and findings | `data_science/eda/eda.py::run_eda` → `data_science/reports/eda_report.md` |
| Model development | `backend/app/services/ml_service.py`, `demand_service.py`; `scripts/train_models.py` |
| Presentation of findings | `admin_dashboard/views/*` (8 pages), Android screens, `documentation/ml_model_report.md` |
| Data-quality reporting | `backend/app/services/data_service.py::quality_report`; `GET /api/v1/analytics/data-quality` |

**Demonstration:** `python -m data_science.preprocessing.cleaning` prints row counts, duplicates
removed, range violations and label coverage, and writes `data_quality.md`.

---

## Unit II — Data Preprocessing (Python, NumPy, SciPy, scikit-learn, Pandas, Matplotlib)

| Topic | Where |
|---|---|
| Pandas filtering, grouping, sorting | `cleaning.py`, `eda.py` (groupby by hour, meal period, item) |
| Missing-value treatment | `clean_queue_observations` (NaN → drop rows lacking required features, counts reported) |
| Duplicate detection | de-duplication on `(canteen_id, observed_at)`; `quality_table` |
| NumPy arrays, aggregation, clipping | `ml_service.py` (`np.array`, `np.clip`, means/stds); `statistics_service.py` |
| SciPy statistical functions | `statistics_service.py` (`stats.t.interval`, `stats.pearsonr`, `stats.ttest_ind`, `stats.mannwhitneyu`, `stats.mode`) |
| scikit-learn pipelines and estimators | `ml_service.py` (`Pipeline(StandardScaler, …)`), `demand_service.py` |
| Matplotlib figures | `data_science/eda/eda.py` (6 figures under `data_science/evaluation/figures/`) |
| Categorical variables | meal-period index, complexity factor, weekday one-hot/ordinal handling |
| Normalisation / standardisation | `StandardScaler` fitted **inside** each pipeline on training rows only |

**Demonstration:** `python -m data_science.eda.eda` writes queue trends, hourly demand, sales
distribution, queue distribution, waste summary and correlation heatmap.

---

## Unit III — Descriptive Statistics

| Topic | Where |
|---|---|
| Mean, median, mode | `statistics_service.py::describe` → `GET /api/v1/analytics/descriptive` |
| Variance, standard deviation | `describe` (sample, n−1) |
| Quartiles, IQR, skewness, kurtosis | `describe` (SciPy skew/kurtosis) |
| Outlier detection and treatment | IQR fences in `describe` and `cleaning._flag_outliers` (flagged, not silently dropped) |
| Covariance and correlation | `statistics_service.py::correlation_report` (sample `covariance_matrix` + Pearson matrix + p-values); EDA heatmap |
| Grouping and sampling context | `meal_period_breakdown`; `queue_service.history` aggregates |
| Distribution analysis | `GET /api/v1/queue/stats` histogram; `queue_distribution` figure |

**Measured example (demo data, 1 040 service records):** mean historical wait 3.9 min, median 3.8 min;
correlation between observed queue length and measured remaining wait r = 0.61.

---

## Unit IV — Statistical Inference (frequentist)

| Topic | Where |
|---|---|
| Point estimates | `inference_report` → `point_estimate.mean_difference_minutes` |
| Confidence intervals | `describe` (mean 95 % t-CI); `inference_report` (CI of the difference) |
| Hypothesis formulation | `H0`: mean wait before = mean wait after; `H1`: differs |
| Test selection and assumptions | Welch independent two-sample t-test — customers are independent and groups are defined by collection period; rationale documented in the response |
| p-values and decision rule | `test.p_value`, `significant_at_0.05` |
| Distribution-free robustness check | Mann-Whitney U |
| Interpretation and limitations | `interpretation`, `limitations[]` returned by the API and shown in the dashboard |
| Before/after data collection design | `service_records.operational_phase` (`before`/`after`) |

**Measured example (demo data):** n = 320 before / 720 after; mean difference −1.60 min
(95 % CI [−1.80, −1.41]); Welch t = −16.19, p ≈ 1.2e−46; Mann-Whitney agrees. The report states
that this is an observational association, not proof of causation.

**Endpoints:** `GET /api/v1/analytics/inference`, `/descriptive`, `/correlation`.
**Dashboard:** *Statistical Reports* page (metrics, CI, p-value, limitations, JSON download).

---

## Unit V — Machine Learning

| Algorithm | Where | Role |
|---|---|---|
| Linear Regression | `ml_service.train_wait_model` | remaining-wait regression (promoted model: MAE 41.7 s, R² 0.64) |
| Decision Tree Regressor (CART) | `ml_service.train_wait_model` | comparison model (MAE 48.8 s, R² 0.39) |
| Historical-mean baseline | same | mandatory baseline (MAE 68.0 s) |
| kNN classifier | `ml_service.crowd_classification` | crowd level classification (accuracy 0.81) |
| Decision Tree Classifier | `crowd_classification` | interpretable rules via `export_text` |
| Logistic Regression | `crowd_classification` | linear classifier (accuracy 0.91) |
| K-means | `ml_service.operating_patterns` | quiet / normal / peak operating profiles (silhouette 0.26) |
| Per-item regressors | `demand_service.train_demand_models` | meal-demand forecasting (16 of 32 series beat baseline) |

Evaluation metrics implemented: MAE, RMSE, R², accuracy, macro precision/recall/F1, confusion
matrices, silhouette score. Every metric is returned with sample counts; artefacts carry version and
training timestamp. **`GET /api/v1/ml/status` / `/ml/evaluation` / `POST /ml/train`.**

Model-selection safeguards (DSA04 Unit V best practice):

1. chronological split — no future leakage;
2. preprocessing fitted on training data only;
3. baseline comparison before promotion;
4. explicit fallback when data is insufficient;
5. documented limitations (small sample, synthetic demo data, derived crowd labels).

---

## Cross-unit evidence in the applications

| Feature | Units demonstrated |
|---|---|
| Student app: wait estimate, crowd badge, freshness, quiet windows | I, III, V |
| Admin dashboard: overview, queue entry, trends | I, II, III |
| Dashboard: demand forecast, surplus, waste analytics | I, II, III, V |
| Dashboard: model comparison and training | II, V |
| Dashboard: statistical reports with p-values and CIs | III, IV |
| Data management: CSV import validation, quality report | I, II |
| Notebooks `data_science/notebooks/01_eda.ipynb`, `02_statistics_and_ml.ipynb` | I–V |
| Reports: `eda_report.md`, `data_quality.md`, `statistical_report.md`, `ml_model_report.md` | I–V |
