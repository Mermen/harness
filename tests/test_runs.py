import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CONTRACT = """# Task

## Harness contract
```json
{"id":"create-file","requires_changes":true,"acceptance":{"AC-1":"Create file"},"checks":{"T-1":"check"}}
```
"""
OPENCODE = """#!/usr/bin/env python3
import json
import os
from pathlib import Path
import sys

if "--version" in sys.argv:
    print("1.19.6")
    sys.exit()

mode = os.environ.get("TEST_SCENARIO", "")
if mode == "manual-resume":
    assert "--session" in sys.argv
    assert "engineering/tester" in sys.argv[-1] and "engineering/reviewer" in sys.argv[-1]
if mode == "isolated":
    for variable in ("UV_CACHE_DIR", "RUFF_CACHE_DIR"):
        cache = Path(os.environ[variable])
        cache.mkdir(parents=True, exist_ok=True)
        (cache / "probe").write_text("ok")
    try:
        (Path(__file__).parent / "outside").write_text("bad")
    except OSError:
        pass
    else:
        sys.exit(1)
if mode == "idle":
    import time
    print("{}", flush=True)
    time.sleep(6)
files = []
if mode != "unchanged":
    Path("result.bin").write_bytes(b"\\x00artifact")
    Path("old.txt").unlink(missing_ok=True)
    files = ["result.bin", "old.txt"]

def emit(event):
    print(json.dumps(dict(event, sessionID="fixture")))

for role in ["coder", "tester", "reviewer"]:
    state = {"input": {"subagent_type": "engineering/" + role}, "status": "completed"}
    emit({"type": "tool_use", "part": {"tool": "task", "state": state}})
report = {
    "status": "Partial" if mode == "partial" else "Completed",
    "summary": "Result",
    "acceptance": [{"id": "wrong" if mode == "wrong-id" else "AC-1",
                    "criterion": "Create file", "status": "passed", "evidence": "file"}],
    "checks": [] if mode == "no-tests" else [
        {"id": "T-1", "command": "other" if mode == "wrong-command" else "check",
         "status": "passed", "evidence": "output"}
    ],
    "reviewed_files": files,
}
emit({"type": "text", "part": {"messageID": "answer", "id": "1", "text": json.dumps(report)}})
"""


class RunTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.project = self.root / "project"
        self.project.mkdir()
        self.env = dict(
            os.environ, XDG_DATA_HOME=str(self.root / "data"), PATH=f"{self.root}:{os.environ['PATH']}"
        )
        self.env.pop("OPENCODE_CONFIG_CONTENT", None)
        fake = self.root / "opencode"
        fake.write_text(OPENCODE)
        fake.chmod(0o755)
        (self.project / "task.md").write_text(CONTRACT)
        (self.project / "old.txt").write_text("original")
        for args in (
            ["init"],
            ["add", "."],
            ["-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-m", "Base"],
        ):
            subprocess.run(["git", *args], cwd=self.project, capture_output=True, check=True)

    def cli(self, *args, status=0, scenario=""):
        result = subprocess.run(
            [ROOT / "bin/harness", *args],
            cwd=self.project,
            timeout=10,
            env=dict(self.env, TEST_SCENARIO=scenario),
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        return result.stdout

    def test_idle_limit_and_retry_budget(self):
        self.cli("task-run", "task.md", "--idle-timeout", "0", status=2)
        self.cli("task-run", "task.md", "--max-retries", "-1", status=2)
        self.cli("task-run", "task.md", "--idle-timeout", "1", status=1, scenario="idle")
        self.cli("task-run", "task.md", "--max-retries", "0", status=1, scenario="wrong-id")
        self.cli("task-run", "task.md", "--max-retries", "2", status=1, scenario="wrong-id")
        runs = json.loads(self.cli("task-list"))
        self.assertEqual(sorted(run["metrics"]["attempts"] for run in runs), [1, 1, 3])
        self.assertTrue(all(run["status"] == "Failed" for run in runs))

    def test_isolated_writes(self):
        try:
            subprocess.run(
                ["bwrap", "--unshare-pid", "--ro-bind", "/", "/", "--", "true"],
                capture_output=True,
                check=True,
            )
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("Bubblewrap with PID namespaces required")
        self.env.update(UV_CACHE_DIR=str(self.root / "uv"), RUFF_CACHE_DIR=str(self.root / "ruff"))
        report = json.loads(self.cli("task-run", "task.md", "--isolate-writes", scenario="isolated"))
        for tool in ("uv", "ruff"):
            cache = Path(report["worktree"]).parent / "runtime" / "cache" / tool
            self.assertEqual((cache / "probe").read_text(), "ok")
            self.assertFalse((self.root / tool).exists())
        self.assertTrue((Path(report["worktree"]) / "result.bin").exists())
        self.assertFalse((self.root / "outside").exists())

    def test_cleanup_by_age(self):
        report = json.loads(self.cli("task-run", "task.md"))
        run_id = report["run_id"]
        worktree = Path(report["worktree"])
        self.cli("task-clean", status=2)
        self.cli("task-clean", run_id, "--older-than", "1", status=2)
        self.cli("task-apply", run_id)
        self.cli("task-clean", "--older-than", "1")
        self.assertTrue(worktree.exists())
        os.utime(worktree.parent / "run.json", (1, 1))
        self.assertIn(run_id, self.cli("task-clean", "--older-than", "1", "--dry-run"))
        self.assertTrue(worktree.exists())
        self.cli("task-clean", "--older-than", "1")
        self.assertFalse(worktree.exists())

    def test_contract_and_metrics_versions(self):
        task = self.project / "task.md"
        for version in (2, 1):
            task.write_text(CONTRACT.replace('{"id":', '{"schema_version":%d,"id":' % version))
            output = self.cli("task-run", "task.md", status=2 if version == 2 else 0)
        self.assertEqual(json.loads(output)["metrics"]["schema_version"], 1)

    def test_legacy_report_without_metadata_is_read_only(self):
        run = self.root / "data/harness/runs/run-archive"
        run.mkdir(parents=True)
        fixture = ROOT / "tests/fixtures/legacy/report.json"
        report = fixture.read_text().replace("/example/project", str(self.project))
        (run / "report.json").write_text(report)
        (item,) = json.loads(self.cli("task-list"))
        self.assertTrue(item["archived"])
        shown = json.loads(self.cli("task-show", run.name))
        self.assertTrue(shown["archived"])
        self.assertEqual(shown["metrics"]["schema_version"], 1)
        for command in ("task-resume", "task-clean", "task-apply"):
            self.cli(command, run.name, status=1)
        self.assertEqual((run / "report.json").read_text(), report)
        self.assertFalse((run / "run.json").exists())

    def test_contract_violations(self):
        for scenario in ("unchanged", "wrong-id", "no-tests", "wrong-command"):
            with self.subTest(scenario=scenario):
                self.cli("task-run", "task.md", scenario=scenario, status=1)

    def test_duplicate_contract_keys_rejected_before_run(self):
        task = self.project / "task.md"
        task.write_text(CONTRACT.replace('"AC-1":', '"AC-1":"other","AC-1":'))
        self.cli("task-run", "task.md", status=2)
        self.assertEqual(json.loads(self.cli("task-list")), [])

    def test_apply_and_clean(self):
        report = json.loads(self.cli("task-run", "task.md", "--profile", "fast"))
        self.assertEqual(report["profile"], "fast")
        self.assertEqual(report["task_id"], "create-file")
        self.assertIn("metrics", report)
        run_id = report["run_id"]
        worktree = Path(report["worktree"])
        self.assertEqual(len(json.loads(self.cli("task-list"))), 1)
        self.assertEqual(json.loads(self.cli("task-show", run_id))["report"], report)
        patch = self.cli("task-diff", run_id)
        self.assertIn("GIT binary patch", patch)
        self.assertIn("old.txt", patch)
        self.cli("task-clean", run_id, status=1)
        self.cli("task-apply", run_id)
        self.assertEqual((self.project / "result.bin").read_bytes(), b"\x00artifact")
        self.assertFalse((self.project / "old.txt").exists())
        ignored = worktree / "ignored.log"
        (self.project / ".git/info/exclude").write_text("ignored.log\n")
        ignored.write_text("keep")
        self.cli("task-clean", run_id, status=1)
        self.assertEqual(ignored.read_text(), "keep")
        ignored.unlink()
        self.cli("task-clean", run_id, "--dry-run")
        self.assertTrue(worktree.exists())
        self.cli("task-clean", run_id)
        self.assertFalse(worktree.exists())

    def test_apply_rejects_conflict_and_unreviewed_edits(self):
        report = json.loads(self.cli("task-run", "task.md"))
        local = self.project / "old.txt"
        local.write_text("local")
        self.cli("task-apply", report["run_id"], status=1)
        self.assertEqual(local.read_text(), "local")
        self.assertFalse((self.project / "result.bin").exists())
        local.write_text("original")
        (Path(report["worktree"]) / "result.bin").write_text("unreviewed")
        self.cli("task-apply", report["run_id"], status=1)
        self.assertFalse((self.project / "result.bin").exists())

    def test_resume_partial(self):
        report = json.loads(self.cli("task-run", "task.md", scenario="partial", status=3))
        run_id = report["run_id"]
        self.cli("task-apply", run_id, status=1)
        resumed = json.loads(self.cli("task-resume", run_id, scenario="manual-resume"))
        self.assertEqual(resumed["run_id"], run_id)
        self.assertEqual(resumed["status"], "Completed")
        self.cli("task-resume", run_id, status=1)
