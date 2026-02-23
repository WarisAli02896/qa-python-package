"""
Pytest conftest: collects test results and writes summary.json for reporting pipeline.
"""
import json
import os
from datetime import datetime

import pytest

# Collect outcomes per test (call phase) for summary counts
_test_outcomes = []


def _project_root():
    """Project root (parent of tests/)."""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_run_config():
    """Load run config written by runner (suite_name, your_name, etc.)."""
    path = os.path.join(_project_root(), ".run_config.json")
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def pytest_runtest_logreport(report):
    """Count pass/fail/skip per test (call phase only)."""
    if report.when != "call":
        return
    if report.passed:
        _test_outcomes.append("passed")
    elif report.skipped:
        _test_outcomes.append("skipped")
    else:
        _test_outcomes.append("failed")


def pytest_sessionfinish(session, exitstatus):
    """After all tests, write summary.json with stats."""
    passed = sum(1 for o in _test_outcomes if o == "passed")
    failed = sum(1 for o in _test_outcomes if o == "failed")
    skipped = sum(1 for o in _test_outcomes if o == "skipped")
    start_time = getattr(session, "_start_time", None)

    total = passed + failed + skipped
    if total == 0:
        duration_sec = 0
    else:
        duration_sec = (datetime.now() - start_time).total_seconds() if start_time else 0
    duration_str = f"{duration_sec:.2f}s"

    config = _load_run_config()
    summary = {
        "build_version": config.get("build_version", "1.0.0"),
        "suite_name": config.get("suite_name", "ReqRes API Tests"),
        "date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "duration": duration_str,
        "branch": config.get("branch", "main"),
        "triggered_by": config.get("triggered_by", "Automation"),
        "total": total,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "your_name": config.get("your_name", "QA Team"),
        "your_position": config.get("your_position", "Test Automation Engineer"),
    }
    if config.get("html_report_path"):
        summary["html_report_path"] = config["html_report_path"]

    # Optional: list of results for TestRail (case_id, status_id). Runner can map test names to case IDs.
    summary["results"] = config.get("results", [])

    reports_dir = os.path.join(_project_root(), "reports")
    os.makedirs(reports_dir, exist_ok=True)
    # Path where pytest-html writes Report.html (for email attachment)
    summary["html_report_path"] = summary.get("html_report_path") or os.path.join(reports_dir, "Report.html")
    out_path = os.path.join(reports_dir, "summary.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print(f"\nWrote test summary to {out_path} (passed={passed}, failed={failed}, skipped={skipped})")


def pytest_sessionstart(session):
    """Record session start for duration and clear outcomes."""
    global _test_outcomes
    _test_outcomes = []
    session._start_time = datetime.now()
