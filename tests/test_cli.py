import pandas as pd
import pytest

from dq.cli import ANOMALY_COLUMNS, RESULT_COLUMNS, main
from dq.load import read_file


def run(data_dir, out_dir, *args):
    return main(["--data-dir", str(data_dir), "--output-dir", str(out_dir), *args])


def outputs(out_dir):
    return read_file(out_dir / "results.csv"), read_file(out_dir / "anomalies.csv")


def test_generate_then_check_everything(tmp_path, capsys):
    assert run(tmp_path / "data", tmp_path / "out", "--generate") == 0
    results, flagged = outputs(tmp_path / "out")
    assert list(results.columns) == RESULT_COLUMNS
    assert list(flagged.columns) == ANOMALY_COLUMNS
    assert len(results) == 60 * 3 * 7
    assert results["run_id"].nunique() == 1
    printed = capsys.readouterr().out
    assert "checked 180 files (3 sources x 60 days" in printed
    assert "SQL cross-check: matches pandas" in printed
    assert "(1260 rows)" in printed


def test_rerun_replaces_output(generated, tmp_path):
    data_dir, _ = generated
    run(data_dir, tmp_path)
    run(data_dir, tmp_path, "--date", "2026-01-20")
    results, _ = outputs(tmp_path)
    assert len(results) == 3 * 7
    assert set(results["run_date"]) == {"2026-01-20"}


def test_append_replaces_only_the_days_checked(generated, tmp_path):
    data_dir, manifest = generated
    day = manifest["anomalies"][0]["date"]
    run(data_dir, tmp_path)
    before_results, before_flagged = outputs(tmp_path)

    run(data_dir, tmp_path, "--date", day, "--append")
    run(data_dir, tmp_path, "--date", day, "--append")
    after_results, after_flagged = outputs(tmp_path)

    assert len(after_results) == len(before_results)
    assert len(after_flagged) == len(before_flagged)
    columns = [c for c in RESULT_COLUMNS if c != "run_id"]
    key = ["run_date", "source", "check_name"]
    pd.testing.assert_frame_equal(
        before_results[columns].sort_values(key, ignore_index=True),
        after_results[columns].sort_values(key, ignore_index=True),
    )
    assert after_results.groupby(key).size().max() == 1
    assert (after_flagged["date"] == day).sum() == (before_flagged["date"] == day).sum()


def test_single_day_still_uses_earlier_days_for_anomalies(generated, tmp_path):
    data_dir, manifest = generated
    anomaly = manifest["anomalies"][0]
    run(data_dir, tmp_path, "--date", anomaly["date"])
    _, flagged = outputs(tmp_path)
    assert anomaly["source"] in set(flagged["source"])


def test_append_starts_a_new_file_when_none_exists(generated, tmp_path):
    run(generated[0], tmp_path, "--date", "2026-01-05", "--append")
    results, _ = outputs(tmp_path)
    assert len(results) == 21


def test_append_refuses_a_file_with_other_columns(generated, tmp_path):
    (tmp_path / "results.csv").write_text("a,b\n1,2\n")
    with pytest.raises(SystemExit, match="expected"):
        run(generated[0], tmp_path, "--append")


@pytest.mark.parametrize(
    "args, message",
    [
        (["--date", "2026-13-01"], "YYYY-MM-DD"),
        (["--date", "2025-01-01"], "no files for 2025-01-01"),
    ],
)
def test_bad_dates_are_rejected(generated, tmp_path, capsys, args, message):
    with pytest.raises(SystemExit) as exit_info:
        run(generated[0], tmp_path, *args)
    assert exit_info.value.code == 2
    assert message in capsys.readouterr().err
    assert not (tmp_path / "results.csv").exists()


def test_missing_data_suggests_generate(tmp_path, capsys):
    with pytest.raises(SystemExit):
        run(tmp_path / "nothing", tmp_path / "out")
    assert "--generate" in capsys.readouterr().err
