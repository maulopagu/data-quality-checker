# Data Quality Checker: Build Plan

Source brief: [`../01_python_data_quality_checker.md`](../01_python_data_quality_checker.md) (about 10 hours).

**Goal:** one command that checks daily sales files, reconciles them against processed output, flags outliers and exports two CSVs.

## Design decisions

These fill gaps in the brief. Confirm or change them before Step 2.

### Data

- 3 sources (`store`, `web`, `partner`) x 60 days = 180 raw files: `data/raw/<source>/<YYYY-MM-DD>.csv`
- Columns: `transaction_id, date, source, product, quantity, amount`
- "Processed output" is a second set of files in `data/processed/`, made by the generator as a copy of raw with a few deliberate losses and changes
- Fixed random seed and fixed start date, so every run gives the same data
- The generator writes `data/planted_errors.json`, listing every error it planted. Tests compare against it; the checker never reads it

### Planted errors

| Check name | What is planted | Where it is caught | Severity |
|---|---|---|---|
| `missing_values` | Blank cells | `checks.py` | warning |
| `duplicate_ids` | Repeated `transaction_id` | `checks.py` | critical |
| `invalid_type` | Text in `amount` or `quantity` | `checks.py` | critical |
| `invalid_date` | Unparseable date, or date that does not match the file | `checks.py` | critical |
| `negative_amount` | Amount below zero | `checks.py` | critical |
| `row_count_match` | Rows dropped from processed | `reconcile.py` | critical |
| `amount_total_match` | Amounts changed in processed | `reconcile.py` | critical |
| anomaly | Daily total spike and drop | `anomalies.py` | listed in `anomalies.csv` |

### Rules

- Read every column as text, then convert. Otherwise pandas may hide or crash on the bad values we want to count
- A blank cell counts only as `missing_values`, not also as a type or date error
- `duplicate_ids` fails every repeat after the first, within one source and day
- Amount totals include every value that parses as a number; differences up to 0.01 pass
- Anomaly: `z = (today - mean) / std`, using the **previous** 14 days (today excluded), per source. Flag when `|z| > 3`. Skip the first 14 days and any window with zero std. Use sample std (`ddof=1`)

### Output contract

- `output/results.csv`: `run_id, run_date, source, check_name, severity, rows_checked, rows_failed, status`
  - One row per day, source and check: 60 x 3 x 7 = 1,260 rows per full run
  - `status` is `PASS` or `FAIL`
- `output/anomalies.csv`: `run_id, source, date, metric, value, mean, std, z_score`
- **`run_date` is the date of the data being checked**, not the day the tool ran. Power BI 3 needs this for its trend and "previous 7 days" measures
- `run_id` identifies one execution. Each run **replaces** both files by default; `--append` adds to them
- Power BI 3 tests "add a new run and refresh", so `--date` checks a single day. Appending a day already in the file would double count it, so the CLI replaces that day's rows

## Layout

```
data-quality-checker/
  generate_data.py
  dq/       __init__.py  checks.py  reconcile.py  anomalies.py  cli.py
  sql/      duplicates.sql  totals.sql
  tests/    conftest.py  test_checks.py  test_reconcile.py  test_anomalies.py  test_sql.py  test_cli.py
  data/     (generated, not committed)
  output/   (generated, not committed)
  README.md  requirements.txt  .gitignore
```

## Steps

Each step ends with something you can run. Commit after each one.

| # | Hours | Build | Finished when |
|---|---|---|---|
| 1 | 1 | `git init`, virtual environment, folders, `requirements.txt` (pandas, numpy, pytest), `.gitignore` | `pip install -r requirements.txt` and `pytest` both run |
| 2 | 1 | `generate_data.py`: clean data, then planted errors and manifest | 180 raw files exist; two runs give identical output |
| 3 | 2 | `checks.py`: five functions, each taking a DataFrame and returning rows checked and failed | Each has a small hand-made test that passes |
| 4 | 1 | `reconcile.py`: row counts and amount totals | Planted losses and changes are found, clean days pass |
| 5 | 1 | `anomalies.py`: rolling 14-day z-score | A hand-calculated example matches; today is not in its own window |
| 6 | 1 | `duplicates.sql`, `totals.sql`, run through `sqlite3` in memory | SQL results equal the pandas results |
| 7 | 1 | `cli.py`: load, check, reconcile, detect, export, print summary | `python -m dq.cli --generate` writes both CSVs |
| 8 | 1 | End-to-end tests against the manifest | Every planted error is detected; output columns match the contract |
| 9 | 1 | `README.md`: setup, command, checks, anomaly rule, screenshot | A fresh clone works by following only the README |

Write the unit tests alongside steps 3 to 6. Step 8 then only covers the full pipeline, which keeps testing from piling up at the end.

## Risks

- **False anomalies:** with only 14 days of history, normal noise can cross 3 std. Keep daily noise even, and inspect any flag that was not planted
- **Missed anomalies:** a spike inflates the std for the next 14 days. Space planted anomalies more than 14 days apart within a source, all after day 14
- **Errors skewing totals:** planted row errors (such as a huge negative amount) can trigger anomalies by accident. Keep their values ordinary in size
- **OneDrive:** this folder syncs, which can slow or lock `.venv` and `.git`. If that happens, move the project outside OneDrive

## Done when

- [ ] One command runs everything from a fresh clone (after installing requirements)
- [ ] Every planted error type is detected, proven by a test
- [ ] README explains the checks and the anomaly rule
- [ ] Output columns match the contract, ready for Power BI 3
