"""Run the real command once and check its output against the manifest."""

import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from dq.cli import ANOMALY_COLUMNS, CHECKS, RESULT_COLUMNS
from dq.load import load, read_file

PROJECT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("e2e")
    data_dir, out_dir = tmp / "data", tmp / "output"
    process = subprocess.run(
        [sys.executable, "-m", "dq.cli", "--generate",
         "--data-dir", str(data_dir), "--output-dir", str(out_dir)],
        cwd=PROJECT, capture_output=True, text=True, stdin=subprocess.DEVNULL,
    )
    manifest = json.loads((data_dir / "planted_errors.json").read_text(encoding="utf-8"))
    return {
        "process": process,
        "manifest": manifest,
        "files": load(data_dir),
        "results": read_file(out_dir / "results.csv"),
        "anomalies": read_file(out_dir / "anomalies.csv"),
    }


def test_command_succeeds(run):
    process = run["process"]
    assert process.returncode == 0, process.stderr
    assert process.stderr == ""
    assert "SQL cross-check: matches pandas" in process.stdout


def test_results_follow_the_contract(run):
    results, files = run["results"], run["files"]
    assert list(results.columns) == RESULT_COLUMNS
    assert len(results) == len(files) * len(CHECKS) == 1260
    assert results["run_id"].nunique() == 1
    assert not results.duplicated(["run_date", "source", "check_name"]).any()
    assert set(zip(results["source"], results["run_date"])) == set(files)
    assert pd.to_datetime(results["run_date"], format="%Y-%m-%d").notna().all()
    severities = dict(zip(results["check_name"], results["severity"]))
    assert severities == {name: severity for name, (severity, _) in CHECKS.items()}

    checked = results["rows_checked"].astype(int)
    failed = results["rows_failed"].astype(int)
    assert ((failed > 0) == (results["status"] == "FAIL")).all()
    assert set(results["status"]) == {"PASS", "FAIL"}
    sizes = {key: len(raw) for key, (raw, _) in files.items()}
    assert (checked == [sizes[k] for k in zip(results["source"], results["run_date"])]).all()


def test_failures_match_planted_errors_exactly(run):
    results, manifest = run["results"], run["manifest"]
    failures = results[results["status"] == "FAIL"]
    found = {
        (r.source, r.run_date, r.check_name): int(r.rows_failed)
        for r in failures.itertuples()
    }
    expected = {
        (e["source"], e["date"], e["check_name"]): len(e["rows"])
        for e in manifest["errors"]
    }
    assert found == expected
    assert {name for _, _, name in expected} == set(CHECKS)


def test_anomalies_follow_the_contract(run):
    anomalies, results = run["anomalies"], run["results"]
    assert list(anomalies.columns) == ANOMALY_COLUMNS
    assert set(anomalies["run_id"]) == set(results["run_id"])
    assert set(anomalies["metric"]) == {"amount_total"}
    assert pd.to_datetime(anomalies["date"], format="%Y-%m-%d").notna().all()
    numbers = anomalies[["value", "mean", "std", "z_score"]].astype(float)
    assert (numbers["z_score"].abs() > 3).all()
    assert (numbers["std"] > 0).all()


def test_every_planted_anomaly_is_flagged(run):
    flagged = {
        (r.source, r.date): float(r.z_score) for r in run["anomalies"].itertuples()
    }
    for anomaly in run["manifest"]["anomalies"]:
        z = flagged[anomaly["source"], anomaly["date"]]
        assert z > 3 if anomaly["direction"] == "spike" else z < -3
