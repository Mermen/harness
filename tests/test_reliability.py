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


class ReliabilityTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.env = dict(
            os.environ,
            XDG_DATA_HOME=str(self.root / "data"),
            HARNESS_BIN_DIR=str(self.root / "bin"),
            PATH=f"{self.root}:{os.environ['PATH']}",
        )
        self.env.pop("OPENCODE_CONFIG_CONTENT", None)

    def command(self, *args, status=0):
        result = subprocess.run(args, cwd=self.root, env=self.env, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def test_extra_plugin_and_symlink_rejected_on_reinstall(self):
        installer = ROOT / "install.sh"
        self.command(installer)
        release = (self.root / "bin/harness").resolve().parents[1]
        version = (ROOT / "VERSION").read_text().strip()
        self.assertIn(f"Harness {version}", self.command(self.root / "bin/harness", "version"))
        plugin = release / "config/plugins/extra.js"
        plugin.touch()
        self.command(installer, status=1)
        plugin.unlink()
        plugin.symlink_to("autonomous-permissions.js")
        self.command(installer, status=1)
        plugin.unlink()
        self.command(installer)

    def test_doctor_detects_permission_and_role_drift(self):
        self.command(ROOT / "install.sh")
        launcher = self.root / "bin/harness"
        agents = launcher.resolve().parents[1] / "config/agents/engineering"
        tester = agents / "tester.md"
        original = tester.read_text()
        self.command(launcher, "doctor")
        tester.write_text(original.replace("testing: allow", "testing: deny"))
        self.command(launcher, "doctor", status=1)
        tester.write_text(original)
        (agents / "unknown.md").write_text(original)
        self.command(launcher, "doctor", status=1)

    def test_doctor_checks_opencode_version(self):
        launcher = ROOT / "bin/harness"
        self.assertIn("opencode", self.command(launcher, "doctor").lower())
        fake = self.root / "opencode"
        fake.write_text("#!/bin/sh\necho 0.0.0\n")
        fake.chmod(0o755)
        self.assertIn("opencode", self.command(launcher, "doctor", status=1).lower())

    def test_timeout_preserves_evidence_and_stops_subprocesses(self):
        self.command("git", "init")
        self.command(
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.org",
            "commit",
            "--allow-empty",
            "-m",
            "Base",
        )
        (self.root / "task.md").write_text("Example task")
        fake = self.root / "opencode"
        fake.write_text("""#!/bin/bash
echo '{}'
bash -c 'trap "touch child-stopped; exit" TERM; touch child-started; sleep 5' &
wait
""")
        fake.chmod(0o755)
        runner = ("python3", ROOT / "bin/task_runner.py", "task-run", "task.md", "--timeout")
        self.command(*runner, "0", status=2)
        self.assertIn("timed out", self.command(*runner, "1", status=1).lower())
        (run,) = (self.root / "data/harness/runs").glob("run-*")
        self.assertEqual((run / "task.md").read_text(), "Example task")
        self.assertIn("{}", (run / "events.jsonl").read_text())
        self.assertTrue((run / "worktree/child-started").exists())
        self.assertTrue((run / "worktree/child-stopped").exists())
