#!/usr/bin/env python3
"""
Run ReqRes API tests and then execute the full reporting pipeline automatically:
1. Run pytest → writes summary.json
2. Insert run stats into DB (from config [database])
3. Create TestRail run and optionally add results (from config [testrail])
4. Send email report (from config [mail])

Usage:
  python run_tests_with_reporting.py [--no-db] [--no-testrail] [--no-email]
  Or with config path: python run_tests_with_reporting.py --config path/to/config.ini

Requires: config.ini (or --config) with [suite_info], [database], [mail], [testrail].
"""
import argparse
import json
import os
import shlex
import subprocess
import sys
from configparser import ConfigParser
from pathlib import Path

# Project root
PROJECT_ROOT = Path(__file__).resolve().parent

# Pytest command (run from project root). Same as:
#   pytest -v --html=reports/Report.html --self-contained-html --json-report --json-report-file=reports/test_summary.json
PYTEST_CMD = (
    "pytest -v --html=reports/Report.html --self-contained-html "
    "--json-report --json-report-file=reports/test_summary.json"
)


def load_ini(config_path: Path) -> ConfigParser:
    """Load config.ini into a ConfigParser."""
    if not config_path.exists():
        raise FileNotFoundError(f"Config not found: {config_path}")
    cp = ConfigParser()
    cp.read(config_path, encoding="utf-8")
    return cp


def build_run_config(cp: ConfigParser) -> dict:
    """Build .run_config.json content from [suite_info] and optional [wdio_demo]."""
    suite = cp["suite_info"] if cp.has_section("suite_info") else {}
    wdio = cp["wdio_demo"] if cp.has_section("wdio_demo") else {}
    build_version = suite.get("build_version") or wdio.get("biuld_version") or wdio.get("build_version") or "1.0.0"
    return {
        "build_version": build_version,
        "suite_name": suite.get("suite_name", "ReqRes API Tests"),
        "branch": os.environ.get("GIT_BRANCH", "main"),
        "triggered_by": os.environ.get("TRIGGERED_BY", "Automation"),
        "your_name": suite.get("your_name", "QA Team"),
        "your_position": suite.get("your_position", "Test Automation Engineer"),
        "results": [],  # optional TestRail results; can be extended later
    }


REPORTS_DIR = PROJECT_ROOT / "reports"


def run_pytest() -> bool:
    """Run pytest with HTML and JSON reports. Uses PYTEST_CMD. Returns True if exit code is 0."""
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    test_path = str(PROJECT_ROOT / "tests" / "api" / "test_reqres.py")
    cmd = [sys.executable, "-m"] + shlex.split(PYTEST_CMD) + [test_path]
    result = subprocess.run(cmd, cwd=PROJECT_ROOT)
    return result.returncode == 0


def load_summary() -> dict:
    """Load summary.json written by pytest conftest (in reports/)."""
    path = REPORTS_DIR / "summary.json"
    if not path.exists():
        raise FileNotFoundError("reports/summary.json not found. Run pytest first.")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def insert_db(cp: ConfigParser, summary: dict) -> bool:
    """Insert test run summary into DB using [database] section."""
    if not cp.has_section("database"):
        print("Skipping DB: no [database] section in config.")
        return False
    db = cp["database"]
    table_name = db.get("table_name", "test_runs")
    # Build row from summary (match common column names)
    row = {
        "suite_name": summary.get("suite_name"),
        "build_version": summary.get("build_version"),
        "total_tests": summary.get("total"),
        "passed": summary.get("passed"),
        "failed": summary.get("failed"),
        "skipped": summary.get("skipped"),
        "duration": summary.get("duration"),
        "execution_date": summary.get("date"),
        "branch": summary.get("branch"),
        "triggered_by": summary.get("triggered_by"),
    }
    try:
        from my_qa_packages.db import create_db_connection, insert_data
        config = {
            "host": db.get("host"),
            "user": db.get("user"),
            "password": db.get("password") or "",
            "database": db.get("database"),
            "port": int(db.get("port", 3306)),
        }
        engine = create_db_connection(config=config)
        if engine is None:
            print("DB connection failed; skipping insert.")
            return False
        ok = insert_data(engine, table_name, row)
        return bool(ok)
    except Exception as e:
        print(f"DB insert error: {e}")
        return False


def run_testrail(cp: ConfigParser, summary: dict) -> bool:
    """Create TestRail run (and optionally add results) using [testrail] section."""
    if not cp.has_section("testrail"):
        print("Skipping TestRail: no [testrail] section in config.")
        return False
    tr = cp["testrail"]
    project_name = tr.get("project_name")
    if not project_name:
        print("Skipping TestRail: project_name not set.")
        return False
    try:
        from my_qa_packages.testrail import TestRailClient
        config = {
            "base_url": tr.get("base_url"),
            "username": tr.get("username"),
            "api_key": tr.get("api_key"),
        }
        client = TestRailClient(config=config)
        # Optional: case_ids for the run (comma-separated in config)
        case_ids_str = tr.get("case_ids", "").strip()
        case_ids = [int(x.strip()) for x in case_ids_str.split(",") if x.strip()] if case_ids_str else []
        if not case_ids:
            print("TestRail: no case_ids in config; skipping run creation.")
            return False
        run_name = tr.get("run_name") or f"{summary.get('suite_name', 'API')} - {summary.get('date', '')}"
        run_description = tr.get("run_description", "")
        suite_id = tr.get("suite_id", "").strip() or None
        run = client.create_test_run(
            project_name=project_name,
            test_case_ids=case_ids,
            suite_id=int(suite_id) if suite_id else None,
            name=run_name,
            description=run_description or None,
        )
        if run:
            print(f"TestRail run created: {run.get('id')}")
            # Optional: add results from summary.results (list of {case_id, status_id, comment?})
            results = summary.get("results") or []
            if results and run.get("id"):
                # Normalize: TestRail add_results expects status_id
                payload = []
                for r in results:
                    payload.append({
                        "case_id": r.get("case_id"),
                        "status_id": r.get("status_id", r.get("status")),
                        "comment": r.get("comment", ""),
                        "elapsed": r.get("elapsed"),
                    })
                if payload:
                    client.update_test_case_status_batch(run["id"], payload)
            return True
        return False
    except Exception as e:
        print(f"TestRail error: {e}")
        return False


def send_email(cp: ConfigParser, summary: dict) -> bool:
    """Send email report using [mail] and EmailTemplate."""
    if not cp.has_section("mail"):
        print("Skipping email: no [mail] section in config.")
        return False
    mail = cp["mail"]
    # Normalize use_tls (config.ini may have use-tls)
    use_tls = mail.get("use_tls", mail.get("use-tls", "true")).lower() in ("true", "1", "yes")
    config = {
        "smtp_server": mail.get("smtp_server"),
        "port": int(mail.get("port", 587)),
        "username": mail.get("username"),
        "password": mail.get("password"),
        "use_tls": use_tls,
        "sender": mail.get("sender"),
    }
    recipients = mail.get("reipients", mail.get("recipients", "")).strip()  # typo in config
    if not recipients:
        print("Skipping email: no recipients (reipients/recipients) in config.")
        return False
    try:
        from my_qa_packages.mailify import Mailer, EmailTemplate
        mailer = Mailer(config=config)
        template = EmailTemplate(summary)
        email_data = template.prepare_email_data()
        subject = f"[{summary.get('suite_name', 'Tests')}] Build {summary.get('build_version', '')} - {summary.get('passed', 0)}/{summary.get('total', 0)} passed"
        mailer.send_mail(
            recipients=[r.strip() for r in recipients.split(",") if r.strip()],
            subject=subject,
            body=email_data["body"],
            attachments=email_data.get("attachments") or None,
            html=False,
        )
        return True
    except Exception as e:
        print(f"Email error: {e}")
        return False


def main():
    parser = argparse.ArgumentParser(description="Run ReqRes API tests and full reporting pipeline.")
    parser.add_argument("--config", type=Path, default=PROJECT_ROOT / "config.ini", help="Path to config.ini")
    parser.add_argument("--no-db", action="store_true", help="Skip DB insertion")
    parser.add_argument("--no-testrail", action="store_true", help="Skip TestRail")
    parser.add_argument("--no-email", action="store_true", help="Skip email")
    args = parser.parse_args()

    cp = load_ini(args.config)
    run_config = build_run_config(cp)

    # Write .run_config.json for pytest conftest
    run_config_path = PROJECT_ROOT / ".run_config.json"
    with open(run_config_path, "w", encoding="utf-8") as f:
        json.dump(run_config, f, indent=2)
    print(f"Wrote {run_config_path}")

    # 1) Run tests → summary.json
    print("\n--- Running ReqRes API tests ---")
    run_pytest()
    summary = load_summary()
    print("\n--- Summary from summary.json ---")
    print(json.dumps(summary, indent=2))

    # 2) DB
    if not args.no_db:
        print("\n--- DB insertion ---")
        insert_db(cp, summary)

    # 3) TestRail
    if not args.no_testrail:
        print("\n--- TestRail ---")
        run_testrail(cp, summary)

    # 4) Email
    if not args.no_email:
        print("\n--- Email ---")
        send_email(cp, summary)

    print("\n--- Pipeline finished ---")
    return 0


if __name__ == "__main__":
    sys.exit(main())
