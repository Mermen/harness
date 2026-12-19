import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET


PYTHON_EXTENSIONS = (".py", ".pyi")
CLANG_EXTENSIONS = (
    ".c",
    ".cc",
    ".cpp",
    ".cxx",
    ".c++",
    ".h",
    ".hh",
    ".hpp",
    ".hxx",
    ".h++",
    ".ino",
    ".C",
    ".H",
)
HUNK = re.compile(rb"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", re.MULTILINE)


def git(file, *args, check=True):
    return subprocess.run(
        ["git", "--literal-pathspecs", *args],
        cwd=file.parent,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=dict(os.environ, LC_ALL="C"),
        check=check,
    )


def baseline(file):
    tracked = git(file, "ls-files", "-z", "--", file.name, check=False)
    if tracked.returncode == 128 and b"not a git repository" in tracked.stderr:
        return None
    tracked.check_returncode()
    if not tracked.stdout:
        return None
    head = git(file, "rev-parse", "--verify", "--quiet", "HEAD", check=False)
    if head.returncode == 1:
        return None
    head.check_returncode()
    revision = head.stdout.decode("ascii").strip()
    return revision if git(file, "ls-tree", "-z", revision, "--", file.name).stdout else None


def format_python(file, revision):
    env = dict(os.environ, GIT_LITERAL_PATHSPECS="1")
    darker = shutil.which("darker")
    if darker:
        # A tool installed with uv or pipx can have Ruff alongside Darker, outside PATH.
        tools = Path(darker).resolve().parent
        if not shutil.which("ruff") and os.access(tools / "ruff", os.X_OK):
            env["PATH"] = os.pathsep.join((str(tools), env.get("PATH", "")))
    if revision:
        if not darker or not shutil.which("ruff", path=env.get("PATH")):
            raise RuntimeError("Install darker[ruff] 3.0 or later for incremental Python formatting.")
        command = [darker, "--formatter=ruff", f"--revision={revision}..:WORKTREE:", "--", file]
    else:
        ruff = shutil.which("ruff", path=env.get("PATH"))
        if not ruff:
            raise RuntimeError("Install Ruff or darker[ruff] for full Python formatting.")
        command = [ruff, "format", "--", file]
    subprocess.run(command, cwd=file.parent, env=env, stdin=subprocess.DEVNULL, check=True)


def format_clang(file, revision):
    if not revision:
        subprocess.run(
            ["clang-format", "-i", "--", file], cwd=file.parent, stdin=subprocess.DEVNULL, check=True
        )
        return
    diff = git(
        file,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-color",
        "--no-renames",
        "--unified=0",
        "--inter-hunk-context=0",
        revision,
        "--",
        file.name,
    ).stdout
    ranges = []
    for start, count in HUNK.findall(diff):
        first = int(start)
        length = int(count or b"1")
        if length:
            ranges.append((first, first + length - 1))
    if not ranges:
        return

    original = file.read_bytes()
    line_offsets = [0, *(match.end() for match in re.finditer(rb"\n", original)), len(original)]
    spans = [(line_offsets[first - 1], line_offsets[last]) for first, last in ranges]
    output = subprocess.run(
        [
            "clang-format",
            "--output-replacements-xml",
            "--sort-includes=false",
            f"--assume-filename={file}",
            *(f"--lines={first}:{last}" for first, last in ranges),
        ],
        cwd=file.parent,
        input=original,
        stdout=subprocess.PIPE,
        check=True,
    ).stdout
    # Even with --lines, clang-format can change surrounding whitespace.
    # Apply only replacements within the changed bytes, ignoring unchanged context.
    chunks = []
    cursor = 0
    for replacement in ET.fromstring(output).findall("replacement"):
        start = int(replacement.attrib["offset"])
        end = start + int(replacement.attrib["length"])
        new = (replacement.text or "").encode("utf-8")
        old = original[start:end]
        prefix = len(os.path.commonprefix((old, new)))
        suffix = len(os.path.commonprefix((old[prefix:][::-1], new[prefix:][::-1])))
        start += prefix
        end -= suffix
        if not any(
            (first <= start < last and end <= last) or first <= start == end == last == len(original)
            for first, last in spans
        ):
            continue
        chunks.extend((original[cursor:start], new[prefix : len(new) - suffix]))
        cursor = end
    if chunks:
        result = b"".join([*chunks, original[cursor:]])
        if result != original and file.read_bytes() == original:
            file.write_bytes(result)


def main():
    parser = argparse.ArgumentParser(description="Format source files using their Git baseline.")
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()
    failed = False
    for path in args.files:
        file = path.absolute()
        if file.is_symlink() or not file.is_file():
            continue
        if file.suffix in PYTHON_EXTENSIONS:
            formatter = format_python
        elif file.suffix in CLANG_EXTENSIONS:
            formatter = format_clang
        else:
            continue
        try:
            formatter(file, baseline(file))
        except (OSError, RuntimeError, subprocess.CalledProcessError, ET.ParseError) as error:
            print(f"Could not format {file}: {error}", file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
