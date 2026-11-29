import pandas as pd
import pytest

from dq.sqlcheck import cross_check, run_query


def frame(ids, amounts):
    return pd.DataFrame({"transaction_id": ids, "amount": amounts}, dtype=str)


RAW = frame(["a", "b", "a", "a", "", ""], ["10.00", "-2.50", "abc", "", "1.2.3", "+4"])
FILES = {
    ("store", "2026-01-01"): (RAW, RAW.drop(index=[0])),
    ("web", "2026-01-01"): (frame(["x"], ["5.00"]), frame([], [])),
}


def test_duplicates_sql_counts_repeats_after_the_first():
    result = run_query(FILES, "duplicates")
    assert result.to_dict("records") == [
        {"file_source": "store", "file_date": "2026-01-01", "rows_failed": 2}
    ]


def test_totals_sql_counts_rows_and_parses_plain_numbers_only():
    result = run_query(FILES, "totals").set_index("file_source")
    store = result.loc["store"]
    assert (store.raw_rows, store.processed_rows) == (6, 5)
    assert store.raw_total == pytest.approx(10.00 - 2.50 + 4)
    assert store.processed_total == pytest.approx(-2.50 + 4)
    web = result.loc["web"]
    assert (web.raw_rows, web.processed_rows, web.raw_total, web.processed_total) == (
        1, 0, 5.0, 0.0,
    )


def test_sql_matches_pandas_on_hand_made_files():
    assert cross_check(FILES) == []


def test_cross_check_reports_a_difference():
    # "1e3" is a number to pandas but not to the SQL pattern.
    raw = frame(["a"], ["1e3"])
    problems = cross_check({("store", "2026-01-01"): (raw, raw)})
    assert len(problems) == 1 and problems[0].startswith("totals:")


def test_sql_matches_pandas_on_generated_data(loaded):
    assert cross_check(loaded) == []
