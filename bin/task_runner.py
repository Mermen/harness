import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


EXIT_CODES = {"Completed": 0, "Partial": 3, "Blocked": 4}
RESULTS = ("passed", "failed", "blocked", "unverified")


def git(directory, *args):
    return subprocess.check_output(["git", "-C", directory, *args], stderr=subprocess.PIPE)


def git_root(directory):
    return Path(os.fsdecode(git(directory, "rev-parse", "--show-toplevel")).rstrip("\n"))


def changed_files(worktree):
    entries = git(worktree, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames")
    return sorted(os.fsdecode(entry[3:]) for entry in entries.split(b"\0") if entry)


def read_task(path, repo):
    source = path.resolve(strict=True)
    if source.suffix != ".md" or not source.is_file():
        raise ValueError("Specify a Markdown file with the .md extension.")
    if git_root(source.parent) != repo:
        raise ValueError("The task file and current directory must be in the same Git worktree.")
    task = source.read_bytes()
    if not task.decode("utf-8").strip():
        raise ValueError("The task file is empty.")
    return source, task


def run_opencode(worktree, task, events_path, session=None, feedback=None):
    command = [
        "opencode",
        "run",
        "--agent",
        "engineering/autonomous-orchestrator",
        "--dir",
        str(worktree),
        "--format",
        "json",
    ]
    if session:
        command.extend(
            [
                "--session",
                session,
                "--",
                f"The previous response did not pass task verification. {feedback} "
                "Resume the original task using the existing worktree and session history. "
                "Finish any remaining implementation, tests, and review before returning the final JSON report.",
            ]
        )
    else:
        command.extend(
            [
                "--file",
                str(task),
                "--",
                "Execute the attached Markdown task in this isolated Git worktree. "
                "Return the final task report as JSON.",
            ]
        )
    events = []
    env = dict(os.environ, PWD=str(worktree), OPENCODE_DB=str(events_path.with_name("opencode.db")))
    with (
        events_path.open("a", encoding="utf-8") as log,
        subprocess.Popen(
            command,
            cwd=worktree,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            env=env,
            text=True,
            encoding="utf-8",
            errors="replace",
        ) as process,
    ):
        for line in process.stdout:
            log.write(line)
            log.flush()
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                print(line.rstrip(), file=sys.stderr)
                continue
            if not isinstance(event, dict):
                continue
            events.append(event)
            if event.get("type") == "tool_use":
                part = event["part"]
                state = part["state"]
                if part["tool"] == "task":
                    role = state.get("input", {}).get("subagent_type", "?")
                    print(f"{role}: {state['status']}", file=sys.stderr)
        if process.wait() or any(event.get("type") == "error" for event in events):
            raise RuntimeError(f"OpenCode failed. See {events_path}.")
    return events


def model_report(events):
    message_id = None
    parts = {}
    for event in events:
        if event.get("type") not in {"step_start", "text"}:
            continue
        part = event["part"]
        if part["messageID"] != message_id:
            message_id = part["messageID"]
            parts.clear()
        if event["type"] == "text":
            parts[part["id"]] = part["text"]
    text = "\n".join(parts.values()).strip()
    fenced = re.fullmatch(r"```(?:json)?\s*\n(.*?)\n```", text, re.DOTALL)
    try:
        report = json.loads(fenced[1] if fenced else text)
    except json.JSONDecodeError as error:
        raise ValueError("OpenCode did not return a final JSON report.") from error
    if not isinstance(report, dict) or report.get("status") not in tuple(EXIT_CODES):
        raise ValueError("Expected a report with status Completed, Partial, or Blocked.")
    if not isinstance(report.get("summary"), str) or not report["summary"].strip():
        raise ValueError("The report is missing a summary.")
    for key, label in (("acceptance", "criterion"), ("checks", "command")):
        items = report.get(key)
        if not isinstance(items, list):
            raise ValueError(f"The report is missing the {key} list.")
        for item in items:
            if (
                not isinstance(item, dict)
                or not isinstance(item.get(label), str)
                or not item[label].strip()
                or item.get("status") not in RESULTS
                or not isinstance(item.get("evidence"), str)
                or not item["evidence"].strip()
            ):
                raise ValueError(f"The report has an invalid entry in {key}.")
    files = report.get("reviewed_files")
    if not isinstance(files, list) or not all(isinstance(file, str) for file in files):
        raise ValueError("The report is missing the list of reviewed files.")
    return report


def verify_completion(report, files, events):
    if report["status"] != "Completed":
        return
    if not report["acceptance"] or any(
        item["status"] != "passed" for item in report["acceptance"] + report["checks"]
    ):
        raise ValueError("Completed requires all acceptance criteria and checks to pass.")
    if set(report["reviewed_files"]) != set(files):
        raise ValueError("The reviewed file list does not match the task changes.")
    if files:
        finished_checks = set()
        for event in events:
            if event.get("type") != "tool_use" or event["part"]["tool"] != "task":
                continue
            state = event["part"]["state"]
            role = state.get("input", {}).get("subagent_type")
            if role == "engineering/coder":
                finished_checks.clear()
            elif state["status"] == "completed":
                finished_checks.add(role)
        if not {"engineering/tester", "engineering/reviewer"} <= finished_checks:
            raise ValueError("The tester and reviewer must run after the last coder call.")


def execute_task(worktree, task, events_path, base):
    history = []
    session = feedback = None
    for attempt in range(2):
        events = run_opencode(worktree, task, events_path, session, feedback)
        history.extend(events)
        if git(worktree, "rev-parse", "HEAD").decode().strip() != base:
            raise RuntimeError("The worktree HEAD changed during the task.")
        files = changed_files(worktree)
        try:
            report = model_report(events)
            verify_completion(report, files, history)
        except ValueError as error:
            session = next((event["sessionID"] for event in reversed(events) if event.get("sessionID")), None)
            if attempt or not session:
                raise
            feedback = str(error)
            print(f"Resuming OpenCode session: {feedback}", file=sys.stderr)
        else:
            return report, files


def main():
    parser = argparse.ArgumentParser(prog="harness task-run")
    parser.add_argument("task", type=Path, help="Markdown task file in the current Git worktree")
    args = parser.parse_args()
    try:
        repo = git_root(Path.cwd())
        source, task = read_task(args.task, repo)
        base = git(repo, "rev-parse", "--verify", "HEAD").decode().strip()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        detail = error.stderr.decode().strip() if isinstance(error, subprocess.CalledProcessError) else error
        print(f"Could not prepare the task: {detail}", file=sys.stderr)
        return 2

    data_home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    runs = (data_home / "harness" / "runs").resolve()
    try:
        runs.mkdir(parents=True, exist_ok=True)
        run = Path(tempfile.mkdtemp(prefix="run-", dir=runs))
        worktree = run / "worktree"
        snapshot = run / "task.md"
        snapshot.write_bytes(task)
        git(repo, "worktree", "add", "--detach", worktree, base)
        print(f"Worktree: {worktree}\nBase commit: {base}", file=sys.stderr)
        print(f"Event log: {run / 'events.jsonl'}", file=sys.stderr)
        if changed_files(worktree):
            raise RuntimeError("The new worktree already contains changes.")
        report, files = execute_task(worktree, snapshot, run / "events.jsonl", base)
        report.update(task=str(source), base_commit=base, worktree=str(worktree), changed_files=files)
        result = json.dumps(report, ensure_ascii=False, indent=2)
        (run / "report.json").write_text(result + "\n", encoding="utf-8")
        print(result)
        return EXIT_CODES[report["status"]]
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        detail = error.stderr.decode().strip() if isinstance(error, subprocess.CalledProcessError) else error
        print(f"Could not finish the run: {detail}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
