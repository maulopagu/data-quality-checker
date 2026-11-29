import pandas as pd

from dq.load import read_file
from generate_data import (
    DAYS,
    HISTORY_DAYS,
    RAW_ERRORS,
    RAW_FILES_PER_ERROR,
    RECONCILE_FILES_PER_ERROR,
    SOURCES,
    START_DATE,
    generate,
)


def snapshot(folder):
    return {
        p.relative_to(folder).as_posix(): p.read_bytes()
        for p in folder.rglob("*")
        if p.is_file()
    }


def planted(manifest, check_name):
    """{(source, date): rows} for one kind of planted error."""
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


def test_each_file_has_at_most_one_kind_of_planting(generated):
    _, manifest = generated
    kinds = {}
    for e in manifest["errors"]:
        kinds.setdefault((e["source"], e["date"]), set()).add(e["check_name"])
    dropped = {"row_count_match", "amount_total_match"}
    assert all(len(k) == 1 or k == dropped for k in kinds.values())
    anomaly_days = {(a["source"], a["date"]) for a in manifest["anomalies"]}
    assert not anomaly_days & kinds.keys()


def test_row_errors_match_manifest_exactly(generated):
    out_dir, manifest = generated
    found = {name: {} for name in RAW_ERRORS}
    for path in (out_dir / "raw").glob("*/*.csv"):
        for name, rows in found_rows(read_file(path), path.stem).items():
            if rows:
                found[name][path.parent.name, path.stem] = rows

    for name in RAW_ERRORS:
        assert len(found[name]) == RAW_FILES_PER_ERROR, name
        assert found[name] == planted(manifest, name), name


def test_processed_differs_from_raw_only_where_planted(generated):
    out_dir, manifest = generated
    dropped = planted(manifest, "row_count_match")
    changed = {
        key: rows
        for key, rows in planted(manifest, "amount_total_match").items()
        if key not in dropped
    }
    assert len(dropped) == len(changed) == RECONCILE_FILES_PER_ERROR

    for path in (out_dir / "raw").glob("*/*.csv"):
        key = path.parent.name, path.stem
        raw = read_file(path)
        processed = read_file(out_dir / "processed" / key[0] / path.name)
        if key in dropped:
            kept = raw.drop(index=dropped[key]).reset_index(drop=True)
            assert kept.equals(processed), key
        elif key in changed:
            differs = list(raw.index[raw["amount"] != processed["amount"]])
            assert differs == changed[key], key
            others = raw.drop(columns="amount")
            assert others.equals(processed.drop(columns="amount")), key
        else:
            assert raw.equals(processed), key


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
                    read_file(out_dir / "raw" / anomaly["source"] / f"{d}.csv")["amount"],
                    errors="coerce",
                ).sum()
                for d in dates[day - HISTORY_DAYS : day + 1]
            ]
        )
        history, today = totals[:-1], totals.iloc[-1]
        z = (today - history.mean()) / history.std(ddof=1)
        assert z > 3 if anomaly["direction"] == "spike" else z < -3, anomaly
