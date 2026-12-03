# Sample data

This folder holds **collection templates only** — no synthetic records are committed.

| Folder | Contents |
|---|---|
| `templates/*_template.csv` | Header-only files for real data collection |
| `templates/*_example.csv` | One example row per dataset (illustrative values) |

Regenerate them with:

```bash
python scripts/export_templates.py
```

Import a filled template through the dashboard (**Data Management → Import CSV**) or:

```bash
curl -X POST "http://localhost:8000/api/v1/data/import?kind=queue_observations" \
  -H "Authorization: Bearer <admin-token>" \
  -F "file=@my_observations.csv"
```

Synthetic demonstration records are generated (never committed) with:

```bash
python scripts/seed_demo.py        # labelled is_demo=true, source="demo"
```
