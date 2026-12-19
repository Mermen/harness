import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
reports = runpy.run_path(str(ROOT / "bin/reports.py"))
verify_completion = reports["verify_completion"]


def task_event(role, status="completed"):
    state = {"input": {"subagent_type": f"engineering/{role}"}, "status": status}
    return {"type": "tool_use", "part": {"tool": "task", "state": state}}


class CompletionTests(unittest.TestCase):
    def setUp(self):
        self.report = {
            "status": "Completed",
            "acceptance": [{"status": "passed"}],
            "checks": [],
            "reviewed_files": ["file"],
        }
        self.events = [task_event("tester"), task_event("reviewer")]

    def test_v1_event_summary_matches_archived_example(self):
        fixture = ROOT / "tests/fixtures/v1"
        expected = json.loads((fixture / "report.json").read_text())["metrics"]
        self.assertEqual(reports["event_summary"](fixture / "events.jsonl", 1, 3.0, 1), expected)

    def test_profile_requirements(self):
        tester = [task_event("tester")]
        verify_completion(dict(self.report, reviewed_files=[]), ["file"], tester, profile="fast")
        with self.assertRaises(ValueError):
            verify_completion(self.report, ["file"], tester)
        with self.assertRaises(ValueError):
            verify_completion(self.report, ["file"], self.events, profile="thorough")
        planned = [task_event("explorer"), task_event("tech-lead"), task_event("coder")]
        verify_completion(self.report, ["file"], planned + self.events, profile="thorough")

        with self.assertRaises(ValueError):
            verify_completion(self.report, ["file"], planned[::-1] + self.events, profile="thorough")

    def test_rejected_review_invalidates_completed_report(self):
        self.events[-1]["part"]["state"]["output"] = (
            '<task_result>\n{"verdict":"rejected","unresolved_findings":["bad"]}\n</task_result>'
        )
        with self.assertRaises(ValueError):
            verify_completion(self.report, ["file"], self.events)

    def test_review_with_commentary_and_fenced_verdict(self):
        state = self.events[-1]["part"]["state"]
        prefix = "<task_result>\nI reviewed the changes.\n\n```json\n"
        suffix = "\n```\nEnd of review.\n</task_result>"
        for payload in (
            '{"verdict":"rejected"}',
            '{"verdict":"approved","unresolved_findings":["bug"]}',
            '{"verdict":"approved","unresolved_findings":null}',
            '{"verdict":"approved","reviewed_files":"file"}',
            '{"verdict":"passed","checks":[{"status":"failed"}]}',
            '{"verdict":"approved","checks":null}',
            '{"verdict":"approved"',
            "{}",
            "[]",
        ):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                state["output"] = prefix + payload + suffix
                verify_completion(self.report, ["file"], self.events)
        state["output"] = prefix + '{"verdict":"approved"}' + suffix
        verify_completion(self.report, ["file"], self.events)

    def test_duplicate_reviewed_files(self):
        self.report["reviewed_files"] = ["file", "file"]
        with self.assertRaises(ValueError):
            verify_completion(self.report, ["file"], self.events)

    def test_latest_check_supersedes_earlier_result(self):
        for role in ("tester", "reviewer"):
            with self.subTest(role=role):
                events = self.events + [task_event(role, "error")]
                with self.assertRaises(ValueError):
                    verify_completion(self.report, ["file"], events)
                verify_completion(self.report, ["file"], events + [task_event(role)])
