"""Check daily sales files and write output/results.csv and output/anomalies.csv.

Run from the project folder:

    python -m dq.cli --generate              make data, then check every day
    python -m dq.cli                         check every day in data/
    python -m dq.cli --date 2026-02-05 --append
                                             check one day and update its rows
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

from dq import anomalies, checks, reconcile, sqlcheck
from dq.load import load

RESULT_COLUMNS = [
    "run_id", "run_date", "source", "check_name",
    "severity", "rows_checked", "rows_failed", "status",
]
ANOMALY_COLUMNS = ["run_id", "source", "date", "metric", "value", "mean", "std", "z_score"]

# check_name: (severity, function of raw file, processed file and file date)
CHECKS = {
    "missing_values": ("warning", lambda raw, processed, date: checks.missing_values(raw)),
    "duplicate_ids": ("critical", lambda raw, processed, date: checks.duplicate_ids(raw)),
    "invalid_type": ("critical", lambda raw, processed, date: checks.invalid_type(raw)),
    "invalid_date": ("critical", lambda raw, processed, date: checks.invalid_date(raw, date)),
    "negative_amount": ("critical", lambda raw, processed, date: checks.negative_amount(raw)),
    "row_count_match": (
        "critical", lambda raw, processed, date: reconcile.row_count_match(raw, processed),
    ),
    "amount_total_match": (
        "critical", lambda raw, processed, date: reconcile.amount_total_match(raw, processed),
    ),
}


def run_checks(files, run_id):
    """One results row per file and check."""
    rows = []
    for (source, date), (raw, processed) in files.items():
        for name, (severity, check) in CHECKS.items():
            checked, failed = check(raw, processed, date)[:2]
            status = "FAIL" if failed else "PASS"
            rows.append((run_id, date, source, name, severity, checked, failed, status))
    return pd.DataFrame(rows, columns=RESULT_COLUMNS)


def find_anomalies(files, days, run_id):
    """Flagged days among `days`, using every file for the history."""
    flagged = anomalies.detect(anomalies.daily_totals(files))
    flagged = flagged[flagged["date"].isin(days)].copy()
    flagged = flagged.round({"value": 2, "mean": 2, "std": 2, "z_score": 3})
    flagged.insert(0, "run_id", run_id)
    return flagged[ANOMALY_COLUMNS]


def write_csv(new, path, columns, day_column, days, append):
    """Write new rows. With append, keep old rows except those for `days`."""
    if append and path.exists():
        old = pd.read_csv(path, dtype=str, keep_default_na=False)
        if list(old.columns) != columns:
            raise SystemExit(
                f"error: {path} has columns {list(old.columns)}, expected {columns}"
            )
        new = pd.concat([old[~old[day_column].isin(days)], new], ignore_index=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    new.to_csv(path, index=False, lineterminator="\n")
    return len(new)


def summary(results, flagged, files, run_id, problems):
    sources = sorted({source for source, _ in files})
    days = sorted({date for _, date in files})
    period = days[0] if len(days) == 1 else f"{days[0]} to {days[-1]}"
    lines = [
        f"Run {run_id}: checked {len(files)} files "
        f"({len(sources)} sources x {len(days)} days, {period})",
        "",
        f"{'Check':<20} {'Severity':<9} {'Failed files':>12} {'Failed rows':>12}",
    ]
    for name, (severity, _) in CHECKS.items():
        rows = results[results["check_name"] == name]
        failed = rows[rows["status"] == "FAIL"]
        lines.append(
            f"{name:<20} {severity:<9} {len(failed):>12} {int(rows['rows_failed'].sum()):>12}"
        )
    lines += ["", f"Anomalies flagged: {len(flagged)}"]
    for row in flagged.itertuples():
        lines.append(f"  {row.date}  {row.source:<8} total {row.value:>10.2f}  z = {row.z_score:+.2f}")
    lines.append(
        "SQL cross-check: matches pandas" if not problems
        else "SQL cross-check: DIFFERS from pandas"
    )
    lines += [f"  {problem}" for problem in problems]
    return "\n".join(lines)


def parse_args(argv):
    parser = argparse.ArgumentParser(
        prog="python -m dq.cli",
        description="Check daily sales files, reconcile them and flag anomalies.",
    )
    parser.add_argument("--data-dir", type=Path, default=Path("data"),
                        help="folder with raw/ and processed/ (default: data)")
    parser.add_argument("--output-dir", type=Path, default=Path("output"),
                        help="folder for results.csv and anomalies.csv (default: output)")
    parser.add_argument("--generate", action="store_true",
                        help="make the sample data first (replaces the data folder's files)")
    parser.add_argument("--date", help="check only this day (YYYY-MM-DD)")
    parser.add_argument("--append", action="store_true",
                        help="keep earlier output, replacing only the rows for the days checked")
    args = parser.parse_args(argv)
    if args.date:
        try:
            datetime.strptime(args.date, "%Y-%m-%d")
        except ValueError:
            parser.error(f"--date must be YYYY-MM-DD, got {args.date!r}")
    return parser, args


def main(argv=None):
    parser, args = parse_args(argv)

    if args.generate:
        from generate_data import generate

        generate(args.data_dir)
        print(f"Generated sample data in {args.data_dir}")

    files = load(args.data_dir)
    if not files:
        parser.error(f"no files found in {args.data_dir / 'raw'}; run with --generate")
    days = sorted({date for _, date in files})
    if args.date:
        if args.date not in days:
            parser.error(f"no files for {args.date} in {args.data_dir / 'raw'}")
        days = [args.date]
    selected = {key: pair for key, pair in files.items() if key[1] in days}

    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    results = run_checks(selected, run_id)
    flagged = find_anomalies(files, days, run_id)
    problems = sqlcheck.cross_check(selected)

    results_path = args.output_dir / "results.csv"
    anomalies_path = args.output_dir / "anomalies.csv"
    result_rows = write_csv(results, results_path, RESULT_COLUMNS, "run_date", days, args.append)
    anomaly_rows = write_csv(flagged, anomalies_path, ANOMALY_COLUMNS, "date", days, args.append)

    print(summary(results, flagged, selected, run_id, problems))
    print(
        f"\nWrote {results_path} ({result_rows} rows) "
        f"and {anomalies_path} ({anomaly_rows} rows)"
    )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
