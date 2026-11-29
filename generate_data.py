"""Make daily sales files with errors planted on purpose.

Writes data/raw/<source>/<date>.csv, a matching data/processed/ set and
data/planted_errors.json. The same seed always gives the same files.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 42
START_DATE = "2026-01-01"
DAYS = 60
SOURCES = ("store", "web", "partner")
PRICES = {"notebook": 8.0, "mug": 12.0, "backpack": 40.0, "lamp": 25.0, "bottle": 18.0}
MIN_ROWS, MAX_ROWS = 95, 105

HISTORY_DAYS = 14
ANOMALY_FACTORS = {"spike": 2.0, "drop": 0.3}

RAW_ERRORS = (
    "missing_values",
    "duplicate_ids",
    "invalid_type",
    "invalid_date",
    "negative_amount",
)
RAW_FILES_PER_ERROR = 4
RECONCILE_FILES_PER_ERROR = 3
ROWS_PER_ERROR = 3


def make_clean(rng):
    """Return {(source, date): DataFrame} with no errors."""
    dates = pd.date_range(START_DATE, periods=DAYS).strftime("%Y-%m-%d")
    products = np.array(list(PRICES))
    files = {}
    for source in SOURCES:
        for date in dates:
            n = int(rng.integers(MIN_ROWS, MAX_ROWS + 1))
            product = rng.choice(products, size=n)
            quantity = rng.integers(1, 6, size=n)
            price = np.array([PRICES[p] for p in product])
            compact = date.replace("-", "")
            files[source, date] = pd.DataFrame(
                {
                    "transaction_id": [f"{source}-{compact}-{i:04d}" for i in range(n)],
                    "date": date,
                    "source": source,
                    "product": product,
                    "quantity": quantity,
                    "amount": price * quantity,
                }
            )
    return files


def plant_anomalies(files, rng):
    """Scale one day up and one day down per source.

    Both days have a full history window, and are more than one window apart
    so the first does not hide the second.
    """
    planted = []
    for source in SOURCES:
        dates = sorted(date for s, date in files if s == source)
        first = int(rng.integers(HISTORY_DAYS, DAYS - HISTORY_DAYS - 1))
        second = int(rng.integers(first + HISTORY_DAYS + 1, DAYS))
        directions = rng.permutation(list(ANOMALY_FACTORS))
        for day, direction in zip((first, second), directions):
            files[source, dates[day]]["amount"] *= ANOMALY_FACTORS[direction]
            planted.append(
                {"source": source, "date": dates[day], "direction": str(direction)}
            )
    return planted


def to_text(files):
    """Turn every column into text, so bad values can be written into it."""
    text = {}
    for key, frame in files.items():
        frame = frame.copy()
        frame["amount"] = frame["amount"].map("{:.2f}".format)
        text[key] = frame.astype(str).astype(object)
    return text


def pick_rows(frame, rng, count=ROWS_PER_ERROR):
    return sorted(int(i) for i in rng.choice(len(frame), size=count, replace=False))


def entry(key, check_name, rows):
    """One manifest record. Rows are 0-based data rows of the raw file."""
    source, date = key
    return {"source": source, "date": date, "check_name": check_name, "rows": rows}


def plant_raw_error(frame, date, check_name, rng):
    """Change a few rows of one file in place and return their positions."""
    if check_name == "duplicate_ids":
        picked = pick_rows(frame, rng, 2 * ROWS_PER_ERROR)
        originals, repeats = picked[:ROWS_PER_ERROR], picked[ROWS_PER_ERROR:]
        frame.loc[repeats, "transaction_id"] = frame.loc[
            originals, "transaction_id"
        ].to_numpy()
        return repeats

    rows = pick_rows(frame, rng)
    for row in rows:
        if check_name == "missing_values":
            column = str(rng.choice(["product", "quantity", "amount"]))
            frame.loc[row, column] = ""
        elif check_name == "invalid_type":
            column = str(rng.choice(["quantity", "amount"]))
            frame.loc[row, column] = "abc"
        elif check_name == "invalid_date":
            next_day = pd.Timestamp(date) + pd.Timedelta(days=1)
            wrong = ["not-a-date", next_day.strftime("%Y-%m-%d")]
            frame.loc[row, "date"] = str(rng.choice(wrong))
        elif check_name == "negative_amount":
            frame.loc[row, "amount"] = "-" + frame.loc[row, "amount"]
        else:
            raise ValueError(f"unknown check: {check_name}")
    return rows


def plant_errors(raw, anomalies, rng):
    """Plant row errors in raw, then build processed with losses and changes.

    Every affected file-day gets one kind of planting only, and anomaly days
    are left alone. Returns (processed, manifest entries).
    """
    anomaly_days = {(a["source"], a["date"]) for a in anomalies}
    free = [key for key in raw if key not in anomaly_days]
    order = iter(rng.permutation(len(free)))

    def next_file():
        return free[int(next(order))]

    errors = []
    for check_name in RAW_ERRORS:
        for _ in range(RAW_FILES_PER_ERROR):
            key = next_file()
            rows = plant_raw_error(raw[key], key[1], check_name, rng)
            errors.append(entry(key, check_name, rows))

    processed = {key: frame.copy() for key, frame in raw.items()}

    for _ in range(RECONCILE_FILES_PER_ERROR):
        key = next_file()
        rows = pick_rows(processed[key], rng)
        processed[key] = processed[key].drop(index=rows)
        errors.append(entry(key, "row_count_match", rows))
        errors.append(entry(key, "amount_total_match", rows))

    for _ in range(RECONCILE_FILES_PER_ERROR):
        key = next_file()
        rows = pick_rows(processed[key], rng)
        for row in rows:
            amount = float(processed[key].loc[row, "amount"])
            processed[key].loc[row, "amount"] = f"{amount + rng.uniform(5, 50):.2f}"
        errors.append(entry(key, "amount_total_match", rows))

    return processed, errors


def write_files(files, folder):
    """Write one CSV per file-day, removing CSVs left by earlier runs."""
    for old in folder.glob("*/*.csv"):
        old.unlink()
    for (source, date), frame in files.items():
        path = folder / source / f"{date}.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(path, index=False, lineterminator="\n")


def generate(out_dir="data", seed=SEED):
    """Write raw files, processed files and the manifest under out_dir."""
    out_dir = Path(out_dir)
    rng = np.random.default_rng(seed)

    clean = make_clean(rng)
    anomalies = plant_anomalies(clean, rng)
    raw = to_text(clean)
    processed, errors = plant_errors(raw, anomalies, rng)

    write_files(raw, out_dir / "raw")
    write_files(processed, out_dir / "processed")
    manifest = {"seed": seed, "errors": errors, "anomalies": anomalies}
    (out_dir / "planted_errors.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return manifest


if __name__ == "__main__":
    result = generate()
    print(
        f"Wrote {len(SOURCES) * DAYS} raw files to data/raw, with "
        f"{len(result['errors'])} planted errors and "
        f"{len(result['anomalies'])} anomalies."
    )
