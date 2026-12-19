"""Run deterministic report checks against two local Harness checkouts."""

import argparse
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from test_runs import RunTests


def trial(launcher, scenario):
    case = RunTests()
    try:
        case.setUp()
        start = time.monotonic()
        result = subprocess.run(
            [launcher, "task-run", "task.md"],
            cwd=case.project,
            env=dict(case.env, TEST_SCENARIO=scenario),
            capture_output=True,
            timeout=15,
        )
        duration = time.monotonic() - start
        logs = list((case.root / "data/harness/runs").glob("*/events.jsonl"))
        if result.returncode not in (0, 1) or len(logs) != 1:
            raise RuntimeError(result.stderr.decode(errors="replace"))
        outputs = sum(json.loads(line)["type"] == "text" for line in logs[0].read_text().splitlines())
        if not outputs:
            raise RuntimeError("Missing model output")
        if result.returncode == 0 and json.loads(result.stdout)["status"] != "Completed":
            raise RuntimeError("Unexpected successful report")
        if result.returncode == 1 and b"Could not finish the run" not in result.stderr:
            raise RuntimeError(result.stderr.decode(errors="replace"))
        return result.returncode, duration, outputs - 1
    finally:
        case.doCleanups()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path, nargs=2)
    for root in parser.parse_args().checkout:
        launcher = root.resolve() / "bin/harness"
        for scenario in ("valid", "wrong-id", "wrong-command", "unchanged", "no-tests"):
            trials = [trial(launcher, scenario) for _ in range(3)]
            codes, durations, retries = zip(*trials)
            print(
                json.dumps(
                    dict(
                        checkout=str(root),
                        scenario=scenario,
                        completed=codes.count(0),
                        median_seconds=round(statistics.median(durations), 3),
                        retries=sum(retries),
                    )
                )
            )


if __name__ == "__main__":
    main()
