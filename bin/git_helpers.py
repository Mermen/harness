import os
from pathlib import Path
import subprocess


def git(directory, *args):
    return subprocess.check_output(["git", "-C", directory, *args], stderr=subprocess.PIPE)


def git_root(directory):
    return Path(os.fsdecode(git(directory, "rev-parse", "--show-toplevel")).rstrip("\n"))


def changed_files(worktree):
    entries = git(worktree, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames")
    return sorted(os.fsdecode(entry[3:]) for entry in entries.split(b"\0") if entry)
