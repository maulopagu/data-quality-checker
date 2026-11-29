"""Find and read the daily files under a data folder."""

from pathlib import Path

import pandas as pd
from pandas.errors import EmptyDataError

COLUMNS = ["transaction_id", "date", "source", "product", "quantity", "amount"]


def empty(columns=COLUMNS):
    return pd.DataFrame({column: pd.Series(dtype=str) for column in columns})


def read_file(path):
    """Read a CSV with every column as text and blank cells as empty strings."""
    try:
        return pd.read_csv(path, dtype=str, keep_default_na=False)
    except EmptyDataError:
        return empty()


def load(data_dir):
    """Return {(source, date): (raw, processed)}, sorted by date then source.

    Files are found at raw/<source>/<date>.csv. A raw file with no processed
    copy is paired with an empty frame, so every row counts as lost.
    """
    data_dir = Path(data_dir)
    paths = sorted(
        (data_dir / "raw").glob("*/*.csv"), key=lambda p: (p.stem, p.parent.name)
    )
    files = {}
    for path in paths:
        raw = read_file(path)
        copy = data_dir / "processed" / path.parent.name / path.name
        processed = read_file(copy) if copy.exists() else empty(raw.columns)
        files[path.parent.name, path.stem] = raw, processed
    return files
