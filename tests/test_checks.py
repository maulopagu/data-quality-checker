import pandas as pd
import pytest

from dq.checks import (
    duplicate_ids,
    invalid_date,
    invalid_type,
    missing_values,
    negative_amount,
)

DATE = "2026-01-01"


def frame(**columns):
    """A clean file of text values, with the given columns replaced."""
    size = len(next(iter(columns.values()))) if columns else 3
    data = {
        "transaction_id": [f"t{i}" for i in range(size)],
        "date": [DATE] * size,
        "source": ["store"] * size,
        "product": ["mug"] * size,
        "quantity": ["1"] * size,
        "amount": ["12.00"] * size,
    }
    data.update(columns)
    return pd.DataFrame(data, dtype=str)


@pytest.mark.parametrize(
    "check",
    [
        missing_values,
        duplicate_ids,
        invalid_type,
        lambda df: invalid_date(df, DATE),
        negative_amount,
    ],
)
def test_clean_and_empty_files_pass(check):
    assert check(frame()) == (3, 0)
    assert check(frame().iloc[:0]) == (0, 0)


def test_missing_values_counts_rows_not_cells():
    df = frame(product=["", "mug", "  "], amount=["", None, "12.00"])
    assert missing_values(df) == (3, 3)


def test_duplicate_ids_fails_repeats_after_the_first():
    df = frame(transaction_id=["a", "b", "a", "a", "", ""])
    assert duplicate_ids(df) == (6, 2)


def test_invalid_type():
    df = frame(
        amount=["abc", "inf", "nan", "12.00", "12.00", "", "-3.50"],
        quantity=["1", "1", "1", "two", "1.5", "", "2"],
    )
    assert invalid_type(df) == (7, 5)


def test_invalid_date():
    df = frame(date=[DATE, "not-a-date", "2026-01-02", "01/01/2026", ""])
    assert invalid_date(df, DATE) == (5, 3)


def test_negative_amount():
    df = frame(amount=["-0.01", "0.00", "5", "-20", "abc", ""])
    assert negative_amount(df) == (6, 2)


def test_finds_exactly_the_planted_errors(loaded, expected_failures):
    checks = {
        "missing_values": missing_values,
        "duplicate_ids": duplicate_ids,
        "invalid_type": invalid_type,
        "invalid_date": invalid_date,
        "negative_amount": negative_amount,
    }
    found = {}
    for (source, date), (raw, _) in loaded.items():
        for name, check in checks.items():
            args = (raw, date) if name == "invalid_date" else (raw,)
            failed = check(*args).rows_failed
            if failed:
                found[source, date, name] = failed
    expected = {k: v for k, v in expected_failures.items() if k[2] in checks}
    assert len(expected) == 20
    assert found == expected
