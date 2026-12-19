from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

from git_helpers import changed_files, git, git_root
from reports import EXIT_CODES, event_summary, require_v1


def runs_directory():
    home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return (home / "harness" / "runs").resolve()


def save(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as tmp:
        json.dump(data, tmp, indent=2)
        tmp.write("\n")
    os.replace(tmp.name, path)


def archived_run(run, repo):
    report = json.loads((run / "report.json").read_text())
    require_v1(report)
    task = Path(report["task"])
    if not task.is_absolute() or not task.is_file() or repo not in task.resolve().parents:
        raise ValueError("Archived task is outside this checkout.")
    try:
        root = git_root(task.parent)
    except subprocess.CalledProcessError:
        raise ValueError("Cannot identify the archived checkout.") from None
    if root != repo or report["status"] not in EXIT_CODES:
        raise ValueError("Invalid archived task.")
    files = report["changed_files"]
    if not isinstance(files, list):
        raise ValueError("Invalid archived inventory.")
    previous = report.get("metrics", {})
    require_v1(previous)
    return dict(
        schema_version=1,
        archived=True,
        id=run.name,
        repo=str(repo),
        task=str(task),
        base_commit=report["base_commit"],
        status=report["status"],
        metrics=event_summary(
            run / "events.jsonl", previous.get("attempts"), previous.get("duration_seconds"), len(files)
        ),
    )


def load(run, repo):
    if not re.fullmatch(r"run-[a-zA-Z0-9_-]+", run.name) or run.is_symlink():
        raise ValueError("Invalid run directory.")
    try:
        meta = json.loads((run / "run.json").read_text())
    except FileNotFoundError:
        return archived_run(run, repo)
    require_v1(meta)
    require_v1(meta.get("metrics", {}))
    meta.setdefault("schema_version", 1)
    if "metrics" in meta:
        meta["metrics"].setdefault("schema_version", 1)
    if meta["repo"] != str(repo) or meta["id"] != run.name:
        raise ValueError("Run does not belong to this checkout.")
    return meta


@contextmanager
def locked(run):
    fd = os.open(run, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Run is busy.") from None
        yield
    finally:
        os.close(fd)


def check_workspace(repo, worktree, base):
    if worktree.resolve() != worktree or git_root(worktree) != worktree:
        raise ValueError("Invalid run worktree.")

    def common(directory):
        return git(directory, "rev-parse", "--path-format=absolute", "--git-common-dir")

    if common(repo) != common(worktree) or git(worktree, "rev-parse", "HEAD").decode().strip() != base:
        raise ValueError("Run repository or HEAD changed.")


def snapshot_tree(worktree, base, files):
    # Capture the working copy including new files without changing either index.
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / "index"))

        def index(*args):
            return subprocess.check_output(["git", "-C", worktree, *args], env=env, stderr=subprocess.PIPE)

        index("read-tree", base)
        index("add", "-A", "--", ".")
        tree = index("write-tree").decode().strip()
    raw = git(worktree, "diff", "--raw", "--no-color", "--no-renames", "-z", base, tree)
    fields = raw.split(b"\0")[:-1]
    if sorted(os.fsdecode(path) for path in fields[1::2]) != files:
        raise ValueError("Cannot represent these changes as a single working tree patch.")
    for info in fields[::2]:
        if b"160000" in info.lstrip(b":").split()[:2]:
            raise ValueError("Submodule changes require manual transfer.")
    return tree


def apply_patch(repo, patch, reverse=False):
    if not patch:
        return
    command = ["git", "-C", repo, "apply", "--whitespace=nowarn"]
    subprocess.run(
        command + ["--check"] + (["--reverse"] if reverse else []),
        input=patch,
        stderr=subprocess.PIPE,
        check=True,
    )
    if not reverse:
        subprocess.run(command, input=patch, stderr=subprocess.PIPE, check=True)


def manage(args, repo, resume):
    runs = runs_directory()
    if args.command == "task-list":
        items = []
        for run in sorted(runs.glob("run-*")):
            try:
                items.append(load(run, repo))
            except (OSError, ValueError, KeyError, TypeError):
                continue
        print(json.dumps(items, indent=2))
        return 0
    if args.command == "task-clean" and args.id is None:
        cutoff = time.time() - args.older_than * 86400
        for candidate in sorted(runs.glob("run-*")):
            try:
                meta = load(candidate, repo)
                if (
                    meta.get("archived")
                    or meta["status"] != "Completed"
                    or (candidate / "run.json").stat().st_mtime >= cutoff
                ):
                    continue
                manage(type(args)(**{**vars(args), "id": candidate.name}), repo, resume)
            except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError, KeyError) as error:
                print(f"Skipped {candidate.name}: {error}", file=sys.stderr)
        return 0
    if not re.fullmatch(r"run-[a-zA-Z0-9_-]+", args.id):
        raise ValueError("Invalid run ID.")
    run = runs / args.id
    if args.command == "task-show":
        meta = load(run, repo)
        if meta["status"] in ("Completed", "Blocked", "Partial"):
            try:
                meta["report"] = json.loads((run / "report.json").read_text())
                require_v1(meta["report"])
            except FileNotFoundError:
                meta["report"] = None
        print(json.dumps(meta, indent=2))
        return 0
    with locked(run):
        meta = load(run, repo)
        if meta.get("archived"):
            raise ValueError("Archived runs are read-only.")
        if args.command == "task-clean" and args.older_than is not None:
            if (
                meta["status"] != "Completed"
                or (run / "run.json").stat().st_mtime >= time.time() - args.older_than * 86400
            ):
                raise ValueError("Run no longer eligible for retention cleanup.")
        worktree = run / "worktree"
        base = meta["base_commit"]
        check_workspace(repo, worktree, base)
        if args.command == "task-resume":
            if meta["status"] == "Completed":
                raise ValueError("Cannot resume a completed run.")
            return resume(run, meta, args.timeout)
        files = changed_files(worktree)
        tree = snapshot_tree(worktree, base, files)
        patch = git(
            worktree,
            "diff",
            "--no-ext-diff",
            "--no-textconv",
            "--no-renames",
            "--binary",
            "--full-index",
            "--no-color",
            "--src-prefix=a/",
            "--dst-prefix=b/",
            base,
            tree,
        )
        if args.command == "task-diff":
            sys.stdout.buffer.write(patch)
        elif args.command == "task-apply":
            if meta["status"] != "Completed" or tree != meta.get("tree"):
                raise ValueError("Only unchanged completed runs can be applied.")
            if set(files).intersection(changed_files(repo)):
                raise ValueError("Local changes overlap the task.")
            if files and git(repo, "--literal-pathspecs", "diff", "--name-only", base, "--", *files):
                raise ValueError("Destination paths have changed since the task started.")
            apply_patch(repo, patch)
            meta["applied"] = True
            save(run / "run.json", meta)
        elif args.command == "task-clean":
            if git(worktree, "ls-files", "-o", "-i", "--exclude-standard"):
                raise ValueError("Run has ignored files. Inspect them before cleanup.")
            if files:
                if not meta.get("applied") or meta.get("tree") != tree:
                    raise ValueError("Run has unsaved changes.")
                if git(worktree, "diff", "--cached", "--name-only"):
                    raise ValueError("Run has staged changes.")
                apply_patch(repo, patch, reverse=True)
            print(f"Remove worktree and run data: {run}")
            if not args.dry_run:
                git(repo, "worktree", "remove", *(["--force"] if files else []), worktree)
                shutil.rmtree(run)
        return 0
