"""Flag daily totals far from the previous days of the same source.

z = (today - mean) / std, where mean and std (sample, ddof=1) come from the
previous 14 days only. A day is flagged when |z| > 3. Days without 14 days of
history, and windows with zero spread, are skipped. Each source should have
one row per day, in date order, with no gaps.
"""

import pandas as pd

from dq.checks import to_number

WINDOW = 14
THRESHOLD = 3.0
METRIC = "amount_total"
COLUMNS = ["source", "date", "metric", "value", "mean", "std", "z_score"]
_MIN_STD = 1e-9  # rolling std of equal values can come out as a tiny non-zero


def daily_totals(files):
    """Sum of amounts that parse as numbers, per source and day of raw files.

    files is {(source, date): (raw, processed)}, as returned by dq.load.load.
    """
    rows = [
        (source, date, float(to_number(raw["amount"]).sum()))
        for (source, date), (raw, _) in files.items()
    ]
    return pd.DataFrame(rows, columns=["source", "date", "value"])


def detect(totals, window=WINDOW, threshold=THRESHOLD):
    """Return the flagged days, with columns COLUMNS, ordered by date then source."""
    flagged = []
    for source, group in totals.groupby("source", sort=True):
        group = group.sort_values("date").reset_index(drop=True)
        history = group["value"].shift(1).rolling(window, min_periods=window)
        mean, std = history.mean(), history.std(ddof=1)
        z = (group["value"] - mean) / std
        hit = (std > _MIN_STD) & (z.abs() > threshold)
        flagged.append(
            pd.DataFrame(
                {
                    "source": source,
                    "date": group["date"],
                    "metric": METRIC,
                    "value": group["value"],
                    "mean": mean,
                    "std": std,
                    "z_score": z,
                }
            )[hit]
        )
    if not flagged:
        return pd.DataFrame(columns=COLUMNS)
    result = pd.concat(flagged, ignore_index=True)
    return result.sort_values(["date", "source"], ignore_index=True)
