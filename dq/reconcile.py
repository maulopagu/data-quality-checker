"""Reconcile one raw file with its processed copy."""

from typing import NamedTuple

import pandas as pd

from dq.checks import CheckResult, to_number

TOLERANCE = 0.01
_FLOAT_SLACK = 1e-9  # so a difference of exactly 0.01 is not failed by rounding


class TotalResult(NamedTuple):
    rows_checked: int
    rows_failed: int
    raw_total: float
    processed_total: float


def row_count_match(raw, processed):
    """Fail by the number of rows the processed copy lost or gained."""
    return CheckResult(len(raw), abs(len(raw) - len(processed)))


def _amounts_by_row(df):
    """Parsed amounts, keyed by transaction_id and how often it appeared before."""
    ids = df["transaction_id"].astype(str)
    key = ids + "#" + df.groupby(ids).cumcount().astype(str)
    return pd.Series(to_number(df["amount"]).to_numpy(), index=key.to_numpy())


def amount_total_match(raw, processed):
    """Compare amount totals, counting only values that parse as numbers.

    Totals within 0.01 pass with no failed rows. Otherwise rows_failed is the
    number of rows, matched by transaction_id, whose amount differs or that
    exist on one side only (at least 1).
    """
    raw_amounts = _amounts_by_row(raw)
    processed_amounts = _amounts_by_row(processed)
    raw_total = float(raw_amounts.sum())
    processed_total = float(processed_amounts.sum())

    failed = 0
    if abs(raw_total - processed_total) > TOLERANCE + _FLOAT_SLACK:
        both = pd.concat([raw_amounts, processed_amounts], axis=1).fillna(0)
        differs = (both[0] - both[1]).abs() > _FLOAT_SLACK
        failed = max(int(differs.sum()), 1)

    return TotalResult(len(raw), failed, raw_total, processed_total)
