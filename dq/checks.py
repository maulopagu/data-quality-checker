"""Row-level checks for one source and day.

Each check takes a DataFrame whose columns are all text, as read by
pd.read_csv(path, dtype=str, keep_default_na=False). A blank cell counts only
as a missing value, so the other checks skip it.
"""

from typing import NamedTuple

import numpy as np
import pandas as pd


class CheckResult(NamedTuple):
    rows_checked: int
    rows_failed: int


def _result(failed):
    """Build a result from a True/False Series with one value per row."""
    return CheckResult(len(failed), int(failed.sum()))


def is_blank(values):
    return values.isna() | (values.astype(str).str.strip() == "")


def to_number(values):
    """Parse text as numbers. Anything else, including inf, becomes NaN."""
    numbers = pd.to_numeric(values, errors="coerce").astype(float)
    return numbers.where(np.isfinite(numbers))


def missing_values(df):
    """Rows with at least one blank cell."""
    return _result(df.apply(is_blank).any(axis=1))


def duplicate_ids(df):
    """Every repeat of a transaction_id after its first appearance."""
    ids = df["transaction_id"]
    return _result(ids.duplicated() & ~is_blank(ids))


def invalid_type(df):
    """Rows where amount is not a number or quantity is not a whole number."""
    amount = to_number(df["amount"])
    quantity = to_number(df["quantity"])
    bad_amount = amount.isna() & ~is_blank(df["amount"])
    bad_quantity = (quantity.isna() | (quantity % 1 != 0)) & ~is_blank(df["quantity"])
    return _result(bad_amount | bad_quantity)


def invalid_date(df, file_date):
    """Rows whose date is not the file's date, written as YYYY-MM-DD."""
    dates = df["date"]
    return _result((dates != file_date) & ~is_blank(dates))


def negative_amount(df):
    """Rows with an amount below zero."""
    return _result(to_number(df["amount"]) < 0)
