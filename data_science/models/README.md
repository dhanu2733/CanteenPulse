# Model artefacts

Trained artefacts are written here by the training pipeline:

| File | Contents |
|---|---|
| `wait_model.joblib` | sklearn `Pipeline` (StandardScaler + estimator), feature list, version, metrics, residual SD |
| `wait_model_meta.json` | Human-readable metadata (no pickle payload) |
| `demand_model.joblib` | One pipeline per `(food_item_id, meal_period)` series plus metrics |
| `demand_meta.json` | Metadata for the demand artefact |

`*.joblib` and `*_meta.json` are git-ignored: they are reproducible build outputs,
not source. Regenerate them with:

```bash
python scripts/train_models.py
```

Rules enforced by the trainer (`backend/app/services/ml_service.py`,
`backend/app/services/demand_service.py`):

1. chronological 80/20 split — the test set is strictly later in time;
2. scalers fitted inside the pipeline on training rows only;
3. historical-mean baseline always evaluated;
4. promotion only when the candidate beats the baseline's test MAE;
5. version = UTC timestamp of training, stored with the artefact;
6. no artefact ⇒ documented queueing/historical-mean fallback with `is_fallback=true`.

The API serves whatever artefact is present; deleting the files falls back safely.
