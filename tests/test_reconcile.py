import pandas as pd
import pytest

from dq.reconcile import amount_total_match, row_count_match


def frame(ids, amounts):
    return pd.DataFrame({"transaction_id": ids, "amount": amounts}, dtype=str)


RAW = frame(["a", "b", "c", "d", "e"], ["10.00", "20.00", "30.00", "abc", "5.50"])


def changed(**amounts):
    processed = RAW.copy()
    for row, amount in amounts.items():
        processed.loc[int(row[1:]), "amount"] = amount
    return processed


def test_identical_files_pass():
    assert row_count_match(RAW, RAW.copy()) == (5, 0)
    result = amount_total_match(RAW, RAW.copy())
    assert result[:2] == (5, 0)
    assert result.raw_total == result.processed_total == 65.5


def test_dropped_rows_fail_both_checks():
    processed = RAW.drop(index=[0, 4])
    assert row_count_match(RAW, processed) == (5, 2)
    assert amount_total_match(RAW, processed)[:2] == (5, 2)


def test_dropping_a_row_with_no_valid_amount_only_changes_the_count():
    processed = RAW.drop(index=[3])
    assert row_count_match(RAW, processed) == (5, 1)
    assert amount_total_match(RAW, processed)[:2] == (5, 0)


def test_changed_amount_fails_total_only():
    processed = changed(r1="25.00")
    assert row_count_match(RAW, processed) == (5, 0)
    result = amount_total_match(RAW, processed)
    assert result[:2] == (5, 1)
    assert result.processed_total == 70.5


@pytest.mark.parametrize(
    "amount, failed", [("20.01", 0), ("19.99", 0), ("20.02", 1), ("19.98", 1)]
)
def test_differences_up_to_one_cent_pass(amount, failed):
    assert amount_total_match(RAW, changed(r1=amount)).rows_failed == failed


def test_offsetting_changes_pass_because_totals_match():
    assert amount_total_match(RAW, changed(r0="15.00", r1="15.00"))[:2] == (5, 0)


def test_extra_row_in_processed():
    processed = pd.concat([RAW, frame(["f"], ["1.00"])], ignore_index=True)
    assert row_count_match(RAW, processed) == (5, 1)
    assert amount_total_match(RAW, processed)[:2] == (5, 1)


def test_repeated_ids_are_matched_in_order():
    raw = frame(["a", "a", "b"], ["1.00", "2.00", "3.00"])
    assert amount_total_match(raw, raw.drop(index=[1]))[:2] == (3, 1)


def test_empty_processed_file():
    processed = RAW.iloc[:0]
    assert row_count_match(RAW, processed) == (5, 5)
    assert amount_total_match(RAW, processed)[:2] == (5, 4)


def test_finds_exactly_the_planted_differences(loaded, expected_failures):
    checks = {"row_count_match": row_count_match, "amount_total_match": amount_total_match}
    found = {}
    for (source, date), (raw, processed) in loaded.items():
        for name, check in checks.items():
            failed = check(raw, processed).rows_failed
            if failed:
                found[source, date, name] = failed
    expected = {k: v for k, v in expected_failures.items() if k[2] in checks}
    assert len(expected) == 9
    assert found == expected
