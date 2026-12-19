import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time


from git_helpers import changed_files, git, git_root
from reports import EXIT_CODES, event_summary, logged_events, model_report, parse_contract, verify_completion
from run_store import locked, manage, runs_directory, save, snapshot_tree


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


@contextmanager
def execution_limit(process, deadline, idle_timeout):
    def expire(*_):
        raise TimeoutError("OpenCode timed out.")

    def terminate(signum, _frame):
        raise SystemExit(128 + signum)

    previous = signal.signal(signal.SIGALRM, expire)
    previous_term = signal.signal(signal.SIGTERM, terminate)

    def arm():
        remaining = deadline - time.monotonic() if deadline is not None else idle_timeout
        if remaining is not None:
            if remaining <= 0:
                expire()
            signal.setitimer(signal.ITIMER_REAL, min(remaining, idle_timeout or remaining))

    try:
        arm()
        yield arm
    except BaseException:
        signal.setitimer(signal.ITIMER_REAL, 0)
        # Descendants may keep stdout open after the group leader has exited.
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(process.pid, sig)
            except ProcessLookupError:
                break
            if sig == signal.SIGTERM:
                time.sleep(0.5)
        raise
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
        signal.signal(signal.SIGTERM, previous_term)


def run_opencode(
    worktree,
    task,
    events_path,
    session=None,
    feedback=None,
    deadline=None,
    profile="standard",
    idle_timeout=None,
    isolate=False,
):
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
    command[-1] += f" Harness profile: {profile}."
    events = []
    env = dict(os.environ, PWD=str(worktree), OPENCODE_DB=str(events_path.with_name("opencode.db")))
    if isolate:
        state = events_path.parent / "runtime"
        state.mkdir(mode=0o700, exist_ok=True)
        if state.is_symlink():
            raise ValueError("Invalid runtime directory.")
        env.update(
            OPENCODE_DB=str(state / "opencode.db"),
            XDG_CACHE_HOME=str(state / "cache"),
            UV_CACHE_DIR=str(state / "cache" / "uv"),
            RUFF_CACHE_DIR=str(state / "cache" / "ruff"),
            XDG_DATA_HOME=str(state / "data"),
            XDG_STATE_HOME=str(state / "state"),
            TMPDIR=str(state),
            GIT_OPTIONAL_LOCKS="0",
        )
        command = [
            "bwrap",
            "--die-with-parent",
            "--unshare-pid",
            "--ro-bind",
            "/",
            "/",
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--bind",
            str(state),
            str(state),
            "--bind",
            str(worktree),
            str(worktree),
            "--",
            *command,
        ]
    with (
        events_path.open("a", encoding="utf-8") as log,
        subprocess.Popen(
            command,
            cwd=worktree,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            env=env,
            start_new_session=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        ) as process,
        execution_limit(process, deadline, idle_timeout) as progress,
    ):
        if process.stdout is None:
            raise RuntimeError("OpenCode stdout pipe is unavailable.")
        for line in process.stdout:
            progress()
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


def execute_task(worktree, task, events_path, base, timeout, meta, session, contract):
    deadline = time.monotonic() + timeout if timeout else None
    history = []
    feedback = None
    if session:
        feedback = (
            "This is a manual resume. Only calls made from this point count for verification. "
            "For changed files, call engineering/tester again after the last edit. "
        )
        if meta["profile"] != "fast":
            feedback += "Also call engineering/reviewer again for the current changes. "
        if meta["profile"] == "thorough":
            feedback += (
                "Start with fresh engineering/explorer and engineering/tech-lead calls before coding. "
            )

    for attempt in range(meta["max_retries"] + 1):
        meta["metrics"]["attempts"] += 1
        events = run_opencode(
            worktree,
            task,
            events_path,
            session,
            feedback,
            deadline,
            meta["profile"],
            meta["idle_timeout"],
            meta["isolate_writes"],
        )
        history.extend(events)
        if git(worktree, "rev-parse", "HEAD").decode().strip() != base:
            raise RuntimeError("The worktree HEAD changed during the task.")
        files = changed_files(worktree)
        try:
            report = model_report(events)
            verify_completion(report, files, history, meta["profile"], contract)
        except ValueError as error:
            session = next((event["sessionID"] for event in reversed(events) if event.get("sessionID")), None)
            if attempt >= meta["max_retries"] or not session:
                raise
            feedback = str(error)
            print(f"Resuming OpenCode session: {feedback}", file=sys.stderr)
        else:
            return report, files


def perform(run, meta, timeout):
    snapshot = run / "task.md"
    contract = parse_contract(snapshot.read_text())
    events = run / "events.jsonl"
    worktree = run / "worktree"
    session = None
    for event in logged_events(events):
        session = event.get("sessionID") or session
    meta.update(status="Running", schema_version=1)
    meta.pop("finished_at", None)
    meta.pop("error", None)
    save(run / "run.json", meta)
    (run / "report.json").unlink(missing_ok=True)
    print(f"Run ID: {run.name}\nWorktree: {worktree}\nBase commit: {meta['base_commit']}", file=sys.stderr)
    print(f"Event log: {events}", file=sys.stderr)
    started = time.monotonic()
    try:
        report, files = execute_task(
            worktree, snapshot, events, meta["base_commit"], timeout, meta, session, contract
        )
        meta["tree"] = snapshot_tree(worktree, meta["base_commit"], files)
    except BaseException as error:
        meta.update(status="Failed", error=str(error))
        raise
    finally:
        metrics = meta["metrics"]
        metrics["duration_seconds"] = round(metrics["duration_seconds"] + time.monotonic() - started, 3)
        meta["metrics"] = metrics = event_summary(events, metrics["attempts"], metrics["duration_seconds"])
        meta["finished_at"] = time.time()
        save(run / "run.json", meta)
    metrics["file_count"] = len(files)
    report.update(
        schema_version=1,
        task_id=(contract or {}).get("id"),
        task=meta["task"],
        base_commit=meta["base_commit"],
        worktree=str(worktree),
        changed_files=files,
        profile=meta["profile"],
        run_id=run.name,
        metrics=metrics,
    )
    save(run / "report.json", report)
    meta.update(status=report["status"])
    save(run / "run.json", meta)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return EXIT_CODES[report["status"]]


def main():
    parser = argparse.ArgumentParser(prog="harness")
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("task-run")
    start.add_argument("task", type=Path)
    start.add_argument("--profile", choices=["fast", "standard", "thorough"], default="standard")
    commands.add_parser("task-list")
    for action in ("show", "diff", "apply", "clean", "resume"):
        command = commands.add_parser("task-" + action)
        command.add_argument("id", nargs="?" if action == "clean" else None)
        if action == "clean":
            command.add_argument(
                "--older-than", type=int, help="Clean completed runs older than DAYS", metavar="DAYS"
            )
            command.add_argument("--dry-run", action="store_true")
    for command in (start, command):
        command.add_argument(
            "--isolate-writes", action="store_true", help="Limit filesystem writes with Bubblewrap"
        )
        command.add_argument("--idle-timeout", type=int, help="Maximum seconds between output lines")
        command.add_argument(
            "--max-retries", type=int, default=1, help="Additional attempts after report validation errors"
        )
        command.add_argument(
            "--timeout", type=int, help="Total OpenCode time limit in seconds, including continuation"
        )
    args = parser.parse_args()
    if getattr(args, "timeout", None) is not None and args.timeout <= 0:
        parser.error("--timeout must be positive")
    if args.command == "task-clean":
        if (args.id is None) == (args.older_than is None) or (
            args.older_than is not None and args.older_than < 1
        ):
            parser.error("Specify a run ID or --older-than with a positive number of days")
    if getattr(args, "idle_timeout", None) is not None and args.idle_timeout <= 0:
        parser.error("--idle-timeout must be positive")
    if getattr(args, "max_retries", 0) < 0:
        parser.error("--max-retries must be nonnegative")

    def launch(run, meta, timeout):
        meta["isolate_writes"] = meta.get("isolate_writes", False) or args.isolate_writes
        meta.update(idle_timeout=args.idle_timeout, max_retries=args.max_retries)
        return perform(run, meta, timeout)

    code = 2 if args.command == "task-run" else 1
    try:
        repo = git_root(Path.cwd())
        if args.command != "task-run":
            return manage(args, repo, launch)
        source, task = read_task(args.task, repo)
        parse_contract(task.decode())
        base = git(repo, "rev-parse", "--verify", "HEAD").decode().strip()
        code = 1
        runs = runs_directory()
        runs.mkdir(parents=True, exist_ok=True)
        run = Path(tempfile.mkdtemp(prefix="run-", dir=runs))
        with locked(run):
            worktree = run / "worktree"
            (run / "task.md").write_bytes(task)
            git(repo, "worktree", "add", "--detach", worktree, base)
            if changed_files(worktree):
                raise RuntimeError("The new worktree already contains changes.")
            meta = dict(
                id=run.name,
                task=str(source),
                repo=str(repo),
                base_commit=base,
                profile=args.profile,
                started_at=time.time(),
                metrics=event_summary(run / "events.jsonl", 0, 0),
            )
            return launch(run, meta, args.timeout)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        detail = (
            error.stderr.decode(errors="replace").strip()
            if isinstance(error, subprocess.CalledProcessError)
            else error
        )
        print(f"Could not finish the run: {detail}", file=sys.stderr)
        return code


if __name__ == "__main__":
    sys.exit(main())
