"""Run the SQL checks in an in-memory SQLite database and compare them with pandas.

The tables raw and processed hold every file's rows, as text, plus
file_source and file_date taken from the file's path.
"""

import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd

from dq.checks import duplicate_ids
from dq.reconcile import amount_total_match

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"
_TOTAL_SLACK = 1e-6


def _table(files, side):
    frames = [
        frames_pair[side].assign(file_source=source, file_date=date)
        for (source, date), frames_pair in files.items()
    ]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def run_query(files, name):
    """Run sql/<name>.sql over files ({(source, date): (raw, processed)})."""
    query = (SQL_DIR / f"{name}.sql").read_text(encoding="utf-8")
    with closing(sqlite3.connect(":memory:")) as conn:
        for index, table in enumerate(("raw", "processed")):
            frame = _table(files, index)
            if frame.empty:
                frame = pd.DataFrame(
                    columns=["file_source", "file_date", "transaction_id", "amount"]
                )
            frame.astype(object).to_sql(table, conn, index=False)
        return pd.read_sql_query(query, conn)


def cross_check(files):
    """Return a list of differences between the SQL and pandas results."""
    problems = []

    sql_duplicates = {
        (r.file_source, r.file_date): int(r.rows_failed)
        for r in run_query(files, "duplicates").itertuples()
    }
    pandas_duplicates = {
        key: result.rows_failed
        for key, (raw, _) in files.items()
        if (result := duplicate_ids(raw)).rows_failed
    }
    if sql_duplicates != pandas_duplicates:
        problems.append(
            f"duplicates: SQL {sql_duplicates} differs from pandas {pandas_duplicates}"
        )

    sql_totals = {
        (r.file_source, r.file_date): r for r in run_query(files, "totals").itertuples()
    }
    for key, (raw, processed) in files.items():
        if raw.empty:
            continue
        row = sql_totals.get(key)
        result = amount_total_match(raw, processed)
        expected = (len(raw), len(processed), result.raw_total, result.processed_total)
        if row is None:
            problems.append(f"totals: {key} missing from SQL result")
            continue
        actual = (row.raw_rows, row.processed_rows, row.raw_total, row.processed_total)
        if actual[:2] != expected[:2] or any(
            abs(a - e) > _TOTAL_SLACK for a, e in zip(actual[2:], expected[2:])
        ):
            problems.append(f"totals: {key} SQL {actual} differs from pandas {expected}")
    return problems
