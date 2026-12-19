import json
import os
from pathlib import Path
import re
import sys

from format_source import CLANG_EXTENSIONS, PYTHON_EXTENSIONS


LANGUAGE_SKILLS = ("cpp-coding", "cpp-ownership", "llvm-development", "python-coding", "python-api")
TASK_ROLES = ("coder", "explorer", "product-manager", "reviewer", "tech-lead", "tester")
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
        "agent": {
            "engineering/coder": {
                "permission": {
                    "external_directory": {
                        "*": "deny" if autonomous else "ask",
                        **dict.fromkeys(references.values(), "allow"),
                    }
                },
            },
            "engineering/reviewer": {
                "permission": {"external_directory": dict.fromkeys(references.values(), "allow")},
            },
            "engineering/tester": {
                "permission": {"external_directory": {references["llvm-development"]: "allow"}},
            },
        },
    }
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


def main():
    autonomous = sys.argv[1:] == ["task-run"]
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
