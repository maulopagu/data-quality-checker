import math

import pandas as pd
import pytest

from dq.anomalies import COLUMNS, daily_totals, detect

# Previous 14 days alternate 100 and 102: mean 101, sample std sqrt(14 / 13).
HISTORY = [100.0, 102.0] * 7
STD = math.sqrt(14 / 13)


def series(values, source="store"):
    dates = pd.date_range("2026-01-01", periods=len(values)).strftime("%Y-%m-%d")
    return pd.DataFrame({"source": source, "date": dates, "value": values})


def test_hand_calculated_spike():
    flagged = detect(series(HISTORY + [110.0]))
    assert list(flagged.columns) == COLUMNS
    assert len(flagged) == 1
    row = flagged.iloc[0]
    assert (row["source"], row["date"], row["metric"]) == ("store", "2026-01-15", "amount_total")
    assert row["value"] == 110.0
    assert row["mean"] == pytest.approx(101.0)
    assert row["std"] == pytest.approx(STD)
    assert row["z_score"] == pytest.approx(9 / STD)


def test_drop_gives_negative_z():
    flagged = detect(series(HISTORY + [90.0]))
    assert flagged["z_score"].tolist() == pytest.approx([-11 / STD])


def test_today_is_not_in_its_own_window():
    # Including today would raise the std to about 2.5 and the z to about 3.3.
    # Excluding it, the std stays near 1.04 and the z is far larger.
    flagged = detect(series(HISTORY + [110.0]))
    assert flagged["std"].iloc[0] == pytest.approx(STD)
    assert flagged["z_score"].iloc[0] > 8


def test_threshold_is_strictly_greater_than_three():
    at_limit = 101.0 + 3 * STD
    assert detect(series(HISTORY + [at_limit - 1e-6])).empty
    assert len(detect(series(HISTORY + [at_limit + 1e-6]))) == 1


def test_first_fourteen_days_are_skipped():
    assert detect(series([100.0, 1000.0, 5.0] * 4 + [100.0, 102.0])).empty


def test_window_with_zero_spread_is_skipped():
    assert detect(series([100.0] * 14 + [500.0])).empty


def test_window_rolls_forward():
    # Day 16's window is days 2-15, which includes the day 15 spike.
    values = HISTORY + [110.0, 101.0]
    flagged = detect(series(values))
    assert flagged["date"].tolist() == ["2026-01-15"]


def test_sources_are_independent():
    both = pd.concat(
        [series(HISTORY + [110.0], "store"), series([v * 10 for v in HISTORY] + [1010.0], "web")]
    )
    flagged = detect(both)
    assert flagged["source"].tolist() == ["store"]


def test_no_data_gives_empty_result():
    flagged = detect(pd.DataFrame(columns=["source", "date", "value"]))
    assert flagged.empty
    assert list(flagged.columns) == COLUMNS


def test_daily_totals_skip_values_that_are_not_numbers():
    raw = pd.DataFrame({"amount": ["10.50", "abc", "", "-2.50"]}, dtype=str)
    totals = daily_totals({("store", "2026-01-01"): (raw, raw)})
    assert totals.to_dict("records") == [
        {"source": "store", "date": "2026-01-01", "value": 8.0}
    ]


def test_finds_every_planted_anomaly(generated, loaded):
    _, manifest = generated
    flagged = detect(daily_totals(loaded))
    found = {(r.source, r.date): r.z_score for r in flagged.itertuples()}
    for anomaly in manifest["anomalies"]:
        z = found[anomaly["source"], anomaly["date"]]
        assert z > 3 if anomaly["direction"] == "spike" else z < -3
    # Noise adds a few unplanted flags. Fail if that grows unexpectedly.
    assert len(found) - len(manifest["anomalies"]) <= 3
