import json
import re


EXIT_CODES = {"Completed": 0, "Partial": 3, "Blocked": 4}
RESULTS = ("passed", "failed", "blocked", "unverified")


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


def parse_contract(text):
    sections = re.split(r"^## Harness contract[ \t]*\r?$", text, flags=re.MULTILINE)
    if len(sections) == 1:
        return None
    match = re.match(r"\s*```json\s*\n(.*?)\n```", sections[1], re.DOTALL)
    if len(sections) != 2 or not match:
        raise ValueError("Expected one JSON block under ## Harness contract.")

    def unique(pairs):
        if len(pairs) != len(dict(pairs)):
            raise ValueError("Duplicate contract key.")
        return dict(pairs)

    contract = json.loads(match[1], object_pairs_hook=unique)
    if (
        not isinstance(contract, dict)
        or set(contract) - {"schema_version", "id", "requires_changes", "acceptance", "checks"}
        or not isinstance(contract.get("requires_changes", False), bool)
        or not contract.get("acceptance")
    ):
        raise ValueError("Invalid Harness contract.")
    require_v1(contract)
    if "id" in contract and (not isinstance(contract["id"], str) or not contract["id"].strip()):
        raise ValueError("Invalid task ID.")
    for key in ("acceptance", "checks"):
        group = contract.setdefault(key, {})
        if not isinstance(group, dict) or any(
            not name.strip() or not isinstance(value, str) or not value.strip()
            for name, value in group.items()
        ):
            raise ValueError(f"Invalid contract {key}.")
    return contract


def positive_verdict(output):
    # Older agents returned plain text. Once a response declares JSON, require
    # one unambiguous verdict even when the agent adds commentary around it.
    if output is None:
        return True
    if isinstance(output, str):
        result = re.search(r"<task_result>(.*?)</task_result>", output, re.DOTALL)
        text = (result[1] if result else output).strip()
        starts = list(re.finditer(r"(?im)^[ \t]*```json\b", text))
        if starts:
            if len(starts) != 1:
                return False
            text = text[starts[0].end() :].lstrip(" \t")
            closing = re.search(r"(?m)^[ \t]*```[ \t]*\r?$", text)
            if not closing:
                return False
            text = text[: closing.start()]
        elif text.startswith("```"):
            fenced = re.fullmatch(r"```\s*\n(.*?)\n[ \t]*```", text, re.DOTALL)
            if not fenced:
                return True
            text = fenced[1]
        elif not text.startswith(("{", "[")):
            return True
        try:
            output = json.loads(text)
        except ValueError:
            return False
    if not isinstance(output, dict) or output.get("verdict") not in ("approved", "passed"):
        return False
    if output.get("unresolved_findings", []) != []:
        return False
    reviewed = output.get("reviewed_files", [])
    if not isinstance(reviewed, list) or not all(isinstance(path, str) for path in reviewed):
        return False
    checks = output.get("checks", [])
    return isinstance(checks, list) and all(
        isinstance(item, dict) and item.get("status") == "passed" for item in checks
    )


def verify_completion(report, files, events, profile="standard", contract=None):
    if report["status"] != "Completed":
        return
    if contract:
        if contract.get("requires_changes") and not files:
            raise ValueError("This contract requires changes.")
        for group in ("acceptance", "checks"):
            for name, value in contract.get(group, {}).items():
                entries = [item for item in report[group] if item.get("id") == name]
                if len(entries) != 1 or (group == "checks" and entries[0]["command"] != value):
                    raise ValueError(f"Missing, mismatched or duplicate {group} ID {name}.")
    if not report["acceptance"] or any(
        item["status"] != "passed" for item in report["acceptance"] + report["checks"]
    ):
        raise ValueError("Completed requires all acceptance criteria and checks to pass.")
    if (profile != "fast" or report["reviewed_files"]) and sorted(report["reviewed_files"]) != sorted(files):
        raise ValueError("The reviewed file list does not match the task changes.")
    if files:
        finished_checks = set()
        planning = set()
        reviewed = False
        for event in events:
            if event.get("type") != "tool_use" or event["part"]["tool"] != "task":
                continue
            state = event["part"]["state"]
            role = state.get("input", {}).get("subagent_type")
            if role in ("engineering/explorer", "engineering/tech-lead") and state["status"] == "completed":
                planning.add(role)
            if role == "engineering/reviewer":
                reviewed = True
            if role == "engineering/coder":
                if profile == "thorough" and len(planning) != 2:
                    raise ValueError("Thorough requires explorer and tech-lead before coding.")
                reviewed = False
                finished_checks.clear()
            elif state["status"] == "completed" and positive_verdict(state.get("output")):
                finished_checks.add(role)
            else:
                finished_checks.discard(role)
        if profile == "thorough" and len(planning) != 2:
            raise ValueError("Thorough requires explorer and tech-lead calls.")
        required = (
            {"engineering/tester"} if profile == "fast" else {"engineering/tester", "engineering/reviewer"}
        )
        if reviewed:
            required.add("engineering/reviewer")
        if not required <= finished_checks:
            raise ValueError("Required verification must succeed after the last coder call.")


def require_v1(data):
    version = data.get("schema_version", 1) if isinstance(data, dict) else None
    if type(version) is not int or version != 1:
        raise ValueError(f"Unsupported schema version: {version}")


def logged_events(path):
    if path.exists():
        with path.open() as stream:
            for line in stream:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if isinstance(event, dict):
                    yield event


def event_summary(path, attempts=None, duration_seconds=None, file_count=None):
    calls = {}
    usage = {}
    for event in logged_events(path):
        part = event.get("part")
        if not isinstance(part, dict):
            continue
        if event.get("type") == "step_finish":
            tokens = part.get("tokens")
            total = tokens.get("total") if isinstance(tokens, dict) else None
            for key, value in (("cost", part.get("cost")), ("tokens", total)):
                if type(value) in (int, float):
                    usage[key] = usage.get(key, 0) + value
        if event.get("type") == "tool_use" and part.get("tool") == "task":
            state = part.get("state")
            args = state.get("input") if isinstance(state, dict) else None
            role = args.get("subagent_type") if isinstance(args, dict) else None
            if isinstance(role, str):
                calls[role] = calls.get(role, 0) + 1
    return dict(
        schema_version=1,
        duration_seconds=duration_seconds,
        attempts=attempts,
        retries=None if attempts is None else max(0, attempts - 1),
        agent_calls=calls,
        review_rounds=calls.get("engineering/reviewer", 0),
        file_count=file_count,
        **usage,
    )
