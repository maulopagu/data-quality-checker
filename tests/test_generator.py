import pandas as pd
import pytest

from generate_data import DAYS, HISTORY_DAYS, SOURCES, START_DATE, generate


@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    out_dir = tmp_path_factory.mktemp("data")
    return out_dir, generate(out_dir)


def read(path):
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def snapshot(folder):
    return {
        p.relative_to(folder).as_posix(): p.read_bytes()
        for p in folder.rglob("*")
        if p.is_file()
    }


def planted_files(manifest, check_name):
    return {
        (e["source"], e["date"]): e["rows"]
        for e in manifest["errors"]
        if e["check_name"] == check_name
    }


def found_rows(raw, date):
    """Rows of one raw file that break each row-level rule."""
    amount = pd.to_numeric(raw["amount"], errors="coerce")
    quantity = pd.to_numeric(raw["quantity"], errors="coerce")
    bad_type = (amount.isna() & (raw["amount"] != "")) | (
        quantity.isna() & (raw["quantity"] != "")
    )
    masks = {
        "missing_values": (raw == "").any(axis=1),
        "duplicate_ids": raw["transaction_id"].duplicated(),
        "invalid_type": bad_type,
        "invalid_date": raw["date"] != date,
        "negative_amount": amount < 0,
    }
    return {name: list(raw.index[mask]) for name, mask in masks.items()}


def test_writes_one_file_per_source_and_day(generated):
    out_dir, _ = generated
    for folder in ("raw", "processed"):
        assert len(list((out_dir / folder).glob("*/*.csv"))) == len(SOURCES) * DAYS


def test_same_seed_gives_identical_files(generated, tmp_path):
    out_dir, _ = generated
    generate(tmp_path)
    assert snapshot(tmp_path) == snapshot(out_dir)


def test_rerun_removes_old_files(tmp_path):
    stale = tmp_path / "raw" / "store" / "1999-01-01.csv"
    stale.parent.mkdir(parents=True)
    stale.write_text("old")
    generate(tmp_path)
    assert not stale.exists()


def test_row_errors_match_manifest_exactly(generated):
    out_dir, manifest = generated
    found = {}
    for path in (out_dir / "raw").glob("*/*.csv"):
        for name, rows in found_rows(read(path), path.stem).items():
            if rows:
                found.setdefault(name, {})[path.parent.name, path.stem] = rows

    for name in found_rows(read(path), path.stem):
        assert found[name] == planted_files(manifest, name), name


def test_reconciliation_errors_match_manifest_exactly(generated):
    out_dir, manifest = generated
    count_diffs, total_diffs = set(), set()
    for path in (out_dir / "raw").glob("*/*.csv"):
        key = path.parent.name, path.stem
        raw = read(path)
        processed = read(out_dir / "processed" / key[0] / path.name)
        if len(raw) != len(processed):
            count_diffs.add(key)
        raw_total = pd.to_numeric(raw["amount"], errors="coerce").sum()
        processed_total = pd.to_numeric(processed["amount"], errors="coerce").sum()
        if abs(raw_total - processed_total) > 0.01:
            total_diffs.add(key)

    assert count_diffs == set(planted_files(manifest, "row_count_match"))
    assert total_diffs == set(planted_files(manifest, "amount_total_match"))


def test_planted_anomalies_stand_out(generated):
    out_dir, manifest = generated
    dates = list(pd.date_range(START_DATE, periods=DAYS).strftime("%Y-%m-%d"))
    assert len(manifest["anomalies"]) == 2 * len(SOURCES)
    for anomaly in manifest["anomalies"]:
        day = dates.index(anomaly["date"])
        assert day >= HISTORY_DAYS
        totals = pd.Series(
            [
                pd.to_numeric(
                    read(out_dir / "raw" / anomaly["source"] / f"{d}.csv")["amount"],
                    errors="coerce",
                ).sum()
                for d in dates[day - HISTORY_DAYS : day + 1]
            ]
        )
        history, today = totals[:-1], totals.iloc[-1]
        z = (today - history.mean()) / history.std(ddof=1)
        assert z > 3 if anomaly["direction"] == "spike" else z < -3, anomaly
