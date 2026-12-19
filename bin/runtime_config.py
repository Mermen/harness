import json
import os
from pathlib import Path
import re
import sys

from format_source import CLANG_EXTENSIONS, PYTHON_EXTENSIONS


LANGUAGE_SKILLS = (
    "cpp-coding",
    "cpp-ownership",
    "llvm-development",
    "python-coding",
    "python-api",
    "debugging",
    "testing",
    "refactoring",
    "performance",
    "cmake",
    "python-packaging",
    "cpp-concurrency",
)
# Only these explicitly scoped subagents can receive skill references.
TASK_SKILLS = {
    "coder": LANGUAGE_SKILLS,
    "explorer": (),
    "product-manager": (),
    "reviewer": LANGUAGE_SKILLS,
    "tech-lead": (),
    "tester": ("llvm-development", "testing", "debugging"),
}
TASK_ROLES = tuple(TASK_SKILLS)
ROLE_SKILLS = {
    **TASK_SKILLS,
    "orchestrator": ("grill-me",),
    "autonomous-orchestrator": (),
    "task-creator": ("grill-me",),
}
JSONC_TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|//[^\r\n]*|/\*[\s\S]*?\*/')
JSONC_TRAILING_COMMA = re.compile(r'"(?:\\.|[^"\\])*"|(,)(?=\s*[}\]])')


def parse_overrides(text):
    # Keep OpenCode's support for comments and trailing commas in caller overrides.
    text = JSONC_TOKEN.sub(lambda token: token[0] if token[0].startswith('"') else " ", text)
    text = JSONC_TRAILING_COMMA.sub(lambda token: "" if token[1] else token[0], text)
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError("OPENCODE_CONFIG_CONTENT must be an object.")
    return value


def merge(defaults, overrides):
    for key, value in overrides.items():
        if isinstance(defaults.get(key), dict) and isinstance(value, dict):
            merge(defaults[key], value)
        else:
            defaults[key] = value
    return defaults


def harness_config(directory, autonomous=False):
    root = directory.parent
    references = {skill: str(directory / "skills" / skill / "references" / "*") for skill in LANGUAGE_SKILLS}
    config = {
        "default_agent": "engineering/orchestrator",
        "lsp": {},
        "mcp": {
            "harness_git": {
                "type": "local",
                "command": [
                    "uv",
                    "run",
                    "--frozen",
                    "--no-dev",
                    "--project",
                    str(root / "vendor" / "mcp-servers" / "src" / "git"),
                    "python",
                    "-B",
                    str(root / "bin" / "git_mcp.py"),
                ],
                "timeout": 30000,
            },
        },
        "formatter": {
            # OpenCode 1.19.6 runs every matching formatter.
            "ruff": {"disabled": True},
            "uv": {"disabled": True},
            "clang-format": {"disabled": True},
            "harness-source": {
                "command": ["python3", str(root / "bin" / "format_source.py"), "$FILE"],
                "extensions": PYTHON_EXTENSIONS + CLANG_EXTENSIONS,
            },
        },
        "permission": {"skill": {"grill-me": "deny"}, "save_task": "deny"},
        "agent": {},
    }
    for role, skills in TASK_SKILLS.items():
        if not skills:
            continue
        external = {"*": "deny" if autonomous else "ask"} if role == "coder" else {}
        external.update({references[name]: "allow" for name in skills})
        config["agent"][f"engineering/{role}"] = {"permission": {"external_directory": external}}
    if autonomous:
        # A rejected approval can interrupt a subagent. Apply direct denials instead.
        for role in TASK_ROLES:
            agent = config["agent"].setdefault(f"engineering/{role}", {})
            agent.setdefault("permission", {})["read"] = {
                "*.env": "deny",
                "*.env.*": "deny",
                "*.env.example": "allow",
            }
        config["experimental"] = {"continue_loop_on_deny": True}
    return config


def check_declarations(config):
    # Check the repository's fixed Markdown layout. Never grant permissions
    # based on names discovered on disk.
    agents = config / "agents/engineering"
    names = {path.stem for path in agents.glob("*.md")}
    if names != ROLE_SKILLS.keys():
        raise ValueError(f"agent inventory mismatch: {sorted(names ^ ROLE_SKILLS.keys())}")
    skills = {path.parent.name for path in (config / "skills").glob("*/SKILL.md")}
    expected = {name for group in ROLE_SKILLS.values() for name in group}
    if skills != expected:
        raise ValueError(f"skill inventory mismatch: {sorted(skills ^ expected)}")
    for role, allowed in ROLE_SKILLS.items():
        frontmatter = (agents / f"{role}.md").read_text().split("---", 2)[1]
        mode = "subagent" if role in TASK_SKILLS else "primary"
        if f"mode: {mode}" not in frontmatter.splitlines():
            raise ValueError(f"unexpected mode for {role}")
        expected_skills = [f"    {name}: allow" for name in allowed]
        if allowed and role in TASK_SKILLS:
            expected_skills.insert(0, '    "*": deny')
        expected_tasks = []
        if role in ("orchestrator", "autonomous-orchestrator"):
            expected_tasks = ['    "*": deny', *(f'    "engineering/{name}": allow' for name in TASK_ROLES)]
        for key, entries in (("skill", expected_skills), ("task", expected_tasks)):
            blocks = re.findall(rf"^  {key}:(.*(?:\n    .*)*)", frontmatter, re.MULTILINE)
            if entries and len(blocks) == 1:
                lines = blocks[0].splitlines()
                if lines[:2] == ["", entries[0]] and sorted(lines[2:]) == sorted(entries[1:]):
                    continue
            elif not entries and not blocks:
                continue
            raise ValueError(f"{role} {key} permissions disagree with the role registry")


def main():
    if sys.argv[1:] == ["--doctor"]:
        root = Path(__file__).resolve().parents[1]
        config = root / "config"
        paths = [
            root / "vendor/mcp-servers/src/git/uv.lock",
            root / "bin/git_mcp.py",
            config / "plugins/autonomous-permissions.js",
            config / "tools/save_task.js",
        ]
        roles = ROLE_SKILLS
        paths.extend(config / "agents/engineering" / f"{role}.md" for role in roles)
        for skill in LANGUAGE_SKILLS:
            paths.append(config / "skills" / skill / "SKILL.md")
            if not any((config / "skills" / skill / "references").glob("*.md")):
                print(f"missing references: {skill}")
                return 1
        missing = [path for path in paths if not path.is_file()]
        for path in missing:
            print(f"missing required: {path}")
        if missing:
            return 1
        try:
            check_declarations(config)
        except (ValueError, OSError, IndexError) as error:
            print(f"invalid role configuration: {error}")
            return 1
        print("ok: agent, skill and Git MCP files")
        return 0
    autonomous = sys.argv[1:] in (["task-run"], ["task-resume"])
    config = harness_config(Path(os.environ["OPENCODE_CONFIG_DIR"]), autonomous)
    try:
        overrides = parse_overrides(os.environ.get("OPENCODE_CONFIG_CONTENT") or "{}")
    except ValueError as error:
        print(f"Invalid OPENCODE_CONFIG_CONTENT: {error}", file=sys.stderr)
        return 2
    print(json.dumps(merge(config, overrides)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
