# Data Quality Checker

A Python tool that validates, reconciles and flags anomalies in daily sales data, tested with pytest.

It checks every daily file for bad rows, reconciles each one against its processed copy, flags unusual daily totals, and writes two CSV files for reporting tools such as Power BI.

![Terminal output of a full run](docs/run-output.svg)

## Setup

You need Python 3.12 or newer.

```
git clone https://github.com/maulopagu/data-quality-checker.git
cd data-quality-checker
python -m venv .venv
```

Activate the virtual environment, then install the requirements:

```
.venv\Scripts\activate          # Windows
source .venv/bin/activate       # macOS or Linux
pip install -r requirements.txt
```

If PowerShell refuses to run the activate script, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, then try again.

## Run

From the project folder:

```
python -m dq.cli --generate
```

This makes the sample data in `data/`, checks all of it, prints a summary and writes `output/results.csv` and `output/anomalies.csv`.

| Option | What it does |
|---|---|
| `--generate` | Make the sample data first. Replaces the files in the data folder |
| `--date YYYY-MM-DD` | Check one day only. Anomaly detection still uses the earlier days as history |
| `--append` | Keep the existing output and replace only the rows for the days checked, so rerunning a day never counts it twice |
| `--data-dir`, `--output-dir` | Use other folders (defaults: `data`, `output`) |

Without `--append`, each run replaces both output files. To add one day to existing output, as a scheduled daily run would:

```
python -m dq.cli --date 2026-02-05 --append
```

The command exits with code 1 if the SQL cross-check disagrees with pandas, and 2 for bad options or missing data.

## Input

Each source has one CSV per day: `data/raw/<source>/<YYYY-MM-DD>.csv`, with the columns `transaction_id, date, source, product, quantity, amount`. The processed copy of each file is at the same path under `data/processed/`.

Every value is read as text and converted afterwards, so bad values are counted instead of crashing the run or being silently converted.

## Checks

Each check runs once per source and day.

| Check | A row fails when | Severity |
|---|---|---|
| `missing_values` | Any cell is blank | warning |
| `duplicate_ids` | Its `transaction_id` already appeared earlier in the file | critical |
| `invalid_type` | `amount` is not a number, or `quantity` is not a whole number | critical |
| `invalid_date` | `date` is not the file's date in `YYYY-MM-DD` form | critical |
| `negative_amount` | `amount` is below zero | critical |
| `row_count_match` | The processed copy has a different number of rows. `rows_failed` is the difference | critical |
| `amount_total_match` | The processed total differs from the raw total by more than 0.01 | critical |

A blank cell counts only as a missing value, not also as a type or date error.

Amount totals include every value that parses as a number. When totals differ, `rows_failed` counts the rows, matched by `transaction_id`, whose amount changed or that exist on only one side. Changes that cancel each other out leave the totals equal, so they pass.

## Anomaly rule

For each source, the daily total of `amount` is compared with the **previous 14 days**, not including the day itself:

```
z = (today's total - mean of previous 14 days) / standard deviation of previous 14 days
```

A day is flagged when `|z| > 3`. The standard deviation is the sample one (`ddof=1`). The first 14 days have no full history, so they are never flagged, and neither is a day whose previous 14 days are all equal.

With only 14 days of history, normal day-to-day variation sometimes crosses 3 standard deviations. With the default sample data, 2 of the 8 flags come from this noise rather than from a planted anomaly.

## Output

`output/results.csv` has one row per day, source and check (1,260 rows for the sample data):

| Column | Meaning |
|---|---|
| `run_id` | When the run happened, as `YYYYMMDD-HHMMSS`. Shared by every row of one run |
| `run_date` | The date of the data checked, not the day the tool ran |
| `source` | `store`, `web` or `partner` |
| `check_name`, `severity` | As in the checks table |
| `rows_checked` | Rows in the raw file |
| `rows_failed` | Rows that failed the check |
| `status` | `FAIL` if any row failed, otherwise `PASS` |

`output/anomalies.csv` has one row per flagged day, with the columns `run_id, source, date, metric, value, mean, std, z_score`. `metric` is `amount_total`, and `mean` and `std` describe the previous 14 days.

## Sample data

`generate_data.py` makes 3 sources x 60 days of sales, starting on 2026-01-01, and plants errors on purpose:

- Each row-level error type in 4 files, 3 rows each
- Dropped rows in 3 processed files, and changed amounts in 3 others
- One spike (amounts x 2) and one drop (amounts x 0.3) per source

It also writes `data/planted_errors.json`, listing every planted error. The tests compare the tool's findings with it; the tool itself never reads it. A fixed random seed means every run makes the same files.

## SQL

`sql/duplicates.sql` and `sql/totals.sql` repeat the duplicate ID check and the reconciliation totals in an in-memory SQLite database. Each run compares their results with the pandas checks and prints whether they match.

## Tests

```
pytest
```

![pytest results: 62 tests passed](docs/pytest-results.svg)

The tests cover each check with small hand-made examples, a hand-calculated anomaly, the SQL queries, and the command's options. End-to-end tests run the full command and confirm that every planted error is found on exactly the planted rows, with no false failures, and that both CSVs follow the column layout above.

## Project layout

```
generate_data.py   sample data with planted errors
dq/
  load.py          finds and reads the daily files
  checks.py        row-level checks
  reconcile.py     row count and amount total reconciliation
  anomalies.py     daily totals and the 14-day z-score
  sqlcheck.py      runs the SQL files and compares them with pandas
  cli.py           the command
sql/               duplicates.sql, totals.sql
tests/             pytest tests
```
