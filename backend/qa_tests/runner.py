"""Record all individual Django test outcomes and write HTML + JSON reports."""
from __future__ import annotations

import html
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

from django.test.runner import DiscoverRunner


class ReportingResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.records = {}

    def startTest(self, test):
        self.records[test.id()] = {"test": test.id(), "status": "RUNNING", "detail": ""}
        super().startTest(test)

    def addSuccess(self, test):
        self.records[test.id()]["status"] = "PASS"
        super().addSuccess(test)

    def addFailure(self, test, err):
        self.records[test.id()]["status"] = "FAIL"
        self.records[test.id()]["detail"] = self._exc_info_to_string(err, test)
        super().addFailure(test, err)

    def addError(self, test, err):
        self.records[test.id()]["status"] = "ERROR"
        self.records[test.id()]["detail"] = self._exc_info_to_string(err, test)
        super().addError(test, err)

    def addSkip(self, test, reason):
        self.records[test.id()]["status"] = "SKIP"
        self.records[test.id()]["detail"] = reason
        super().addSkip(test, reason)


class QueueBeeReportRunner(DiscoverRunner):
    def get_resultclass(self):
        return ReportingResult

    def run_suite(self, suite, **kwargs):
        result = super().run_suite(suite, **kwargs)
        records = sorted(result.records.values(), key=lambda item: item["test"])
        totals = {status: sum(r["status"] == status for r in records) for status in ("PASS", "FAIL", "ERROR", "SKIP")}
        report = {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "database": "Django temporary isolated test database (not db.sqlite3)",
            "total": len(records),
            "summary": totals,
            "tests": records,
        }
        target = Path.cwd()
        (target / "queuebee_functional_results.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        rows = []
        for record in records:
            style = "pass" if record["status"] == "PASS" else "fail"
            detail = "<details><summary>Failure details</summary><pre>" + html.escape(record["detail"][:6000]) + "</pre></details>" if record["detail"] else ""
            rows.append(f"<tr><td>{html.escape(record['test'])}</td><td class='{style}'>{html.escape(record['status'])}</td><td>{detail}</td></tr>")
        document = """<!doctype html><html lang='en'><meta charset='utf-8'><title>QueueBee · Functional API Tests</title>
<style>body{font:14px/1.6 system-ui,Arial;color:#183b37;background:#f5f8f7;padding:28px;max-width:1240px;margin:auto}h1{margin-bottom:0}.muted{color:#71817e}.summary{display:flex;gap:12px;flex-wrap:wrap;margin:20px 0}.metric{background:white;border:1px solid #dde8e5;border-radius:12px;padding:12px 25px}.metric b{display:block;font-size:26px}table{width:100%;border-collapse:collapse;background:white}th,td{border-bottom:1px solid #e2e8e5;padding:9px;text-align:left;vertical-align:top}th{background:#e5f3ee}.pass{color:#087d58;font-weight:700}.fail{color:#b83232;font-weight:700}pre{white-space:pre-wrap;word-break:break-word;max-width:750px;color:#a23030}details{max-width:800px;cursor:pointer}</style>
<h1>QueueBee · Functional API Test Report</h1>
<p class='muted'>Automatic HTTP requests, database assertions, permissions and workflow checks · isolated SQLite test database</p>
<div class='summary'>"""
        for label in ("PASS", "FAIL", "ERROR", "SKIP"):
            document += f"<div class='metric'>{label}<b>{totals[label]}</b></div>"
        document += "</div><table><tr><th>Test</th><th>Result</th><th>Details</th></tr>" + "\n".join(rows) + "</table></html>"
        (target / "queuebee_functional_results.html").write_text(document, encoding="utf-8")
        print("\nReport saved: queuebee_functional_results.html and queuebee_functional_results.json")
        return result
