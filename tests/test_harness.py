import concurrent.futures
import errno
import http.server
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import textwrap
import threading
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]


def report(status="Completed", reviewed_files=()):
    return json.dumps(
        {
            "status": status,
            "summary": "Task result",
            "acceptance": [
                {
                    "criterion": "Return the requested outcome.",
                    "status": {"Completed": "passed", "Partial": "unverified", "Blocked": "blocked"}[status],
                    "evidence": "Integration fixture",
                }
            ],
            "checks": [],
            "reviewed_files": list(reviewed_files),
        }
    )


def tool_call(name, **arguments):
    return name, arguments


class FixtureModel(http.server.BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        text, tool = self.reply(request)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.chunk(request, {"role": "assistant"})
        if tool:
            name, arguments = tool
            previous_calls = sum(item["role"] == "tool" for item in request["messages"])
            self.chunk(
                request,
                {
                    "tool_calls": [
                        {
                            "index": 0,
                            "id": f"call_{name}_{previous_calls}",
                            "type": "function",
                            "function": {"name": name, "arguments": json.dumps(arguments)},
                        }
                    ]
                },
            )
            self.chunk(request, {}, "tool_calls")
        else:
            self.chunk(request, {"content": text})
            self.chunk(request, {}, "stop")
        self.wfile.write(b"data: [DONE]\n\n")

    def chunk(self, request, delta, reason=None):
        event = {
            "id": "test",
            "object": "chat.completion.chunk",
            "created": 0,
            "model": request["model"],
            "choices": [{"index": 0, "delta": delta, "finish_reason": reason}],
        }
        self.wfile.write(("data: " + json.dumps(event) + "\n\n").encode())

    def reply(self, request):
        tools = {item["function"]["name"] for item in request.get("tools") or []}
        messages = request["messages"]
        user_input = json.dumps([message["content"] for message in messages if message["role"] == "user"])
        results = [message for message in messages if message["role"] == "tool"]
        if "save_task" in tools and "FIXTURE_CREATE" in user_input and not results:
            return "", tool_call(
                "save_task", slug="recover", mode="create", content="# Test\nFIXTURE_INTERRUPTED\n"
            )
        if "task" in tools:
            if "FIXTURE_TUI" in user_input:
                if not results:
                    return "", tool_call("read", filePath="approval.txt")
                if "Approval is unavailable in autonomous mode" not in json.dumps(results[0]):
                    return "Expected an automatic refusal for autonomous mode.", None
                results = results[1:]
            for status in ("Blocked", "Partial"):
                if f"FIXTURE_{status.upper()}" in user_input:
                    return report(status), None
            if "FIXTURE_MALFORMED" in user_input:
                return "This response has no machine-readable report.", None
            interrupted = "FIXTURE_INTERRUPTED" in user_input
            user_turns = sum(message["role"] == "user" for message in messages)
            if interrupted and len(results) == 1 and user_turns == 1:
                return "The first implementation is ready. Verification is still pending.", None
            roles = ("coder", "tester", "reviewer")
            if interrupted:
                roles += ("coder", "tester", "reviewer")
            if len(results) < len(roles):
                role = roles[len(results)]
                prompt = f"FIXTURE_CHILD_{role.upper()}"
                if role == "coder" and interrupted:
                    prompt += "_FIX" if results else "_ASK"
                if role == "coder" and "FIXTURE_TUI" in user_input:
                    prompt += "_TUI"
                if role == "reviewer" and interrupted and len(results) == 2:
                    prompt += "_FIND"
                return "", tool_call(
                    "task",
                    description=f"Run fixture {role}",
                    prompt=prompt,
                    subagent_type=f"engineering/{role}",
                )
            reviewed = () if "FIXTURE_UNREVIEWED" in user_input else ("deliverable.txt", "notes.txt")
            return report(reviewed_files=reviewed), None
        if "FIXTURE_CHILD_CODER" in user_input and "write" in tools:
            if "FIXTURE_CHILD_CODER_TUI" in user_input:
                if not results:
                    return "", tool_call("read", filePath=".env")
                if "Approval is unavailable in autonomous mode" not in json.dumps(results[0]):
                    return "Expected an automatic refusal for autonomous mode.", None
                results = results[1:]
            if "FIXTURE_CHILD_CODER_FIX" in user_input:
                if not results:
                    return "", tool_call("write", filePath="deliverable.txt", content="reviewed result\n")
                return "Fixed the review finding in deliverable.txt.", None
            if "FIXTURE_CHILD_CODER_ASK" in user_input:
                if not results:
                    return "", tool_call("read", filePath=".env")
                if "prevents you from using this specific tool call" not in json.dumps(results[0]):
                    return "Expected the read to be denied.", None
                if len(results) == 1:
                    return "", tool_call("read", filePath="approval.txt")
                if "rejected permission" not in json.dumps(results[1]):
                    return "Expected the approval request to be rejected.", None
                results = results[2:]
            if not results:
                return "", tool_call("write", filePath="deliverable.txt", content="new result\n")
            if len(results) == 1:
                return "", tool_call("write", filePath="notes.txt", content="updated notes\n")
            return "Changed deliverable.txt and notes.txt.", None
        if "FIXTURE_CHILD_TESTER" in user_input and "bash" in tools and not results:
            return "", tool_call("bash", command="test -s deliverable.txt", description="Check the result")
        if "FIXTURE_CHILD_REVIEWER" in user_input:
            if "bash" in tools or "harness_git_git_changed_files" not in tools:
                return "Unexpected tools for the reviewer.", None
            if not results:
                return "", tool_call("harness_git_git_changed_files")
            inventory = json.dumps(results[0])
            if not all(name in inventory for name in ("deliverable.txt", "notes.txt")):
                return "The Git MCP inventory is incomplete.", None
            if len(results) == 1:
                return "", tool_call("read", filePath="deliverable.txt")
            if len(results) == 2:
                return "", tool_call("read", filePath="notes.txt")
            if "FIXTURE_CHILD_REVIEWER_FIND" in user_input:
                return "Finding: deliverable.txt must contain the reviewed result.", None
            return "Reviewed deliverable.txt and notes.txt.", None
        return "Fixture check complete.", None


class HarnessIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FixtureModel)
        cls.worker = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.worker.join()

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="harness test ")

        def cleanup_scratch():
            # OpenCode can still finish writing a snapshot while tmux closes.
            for attempt in range(10):
                try:
                    temporary.cleanup()
                    return
                except OSError as error:
                    if error.errno != errno.ENOTEMPTY or attempt == 9:
                        raise
                    time.sleep(0.1)

        self.addCleanup(cleanup_scratch)
        self.scratch = Path(temporary.name)
        test_home = self.scratch / "opencode-home"
        test_home.mkdir()
        provider = {
            "npm": "@ai-sdk/openai-compatible",
            "name": "Test fixture",
            "options": {
                "baseURL": f"http://127.0.0.1:{self.server.server_port}/v1",
                "apiKey": "fixture",
            },
            "models": {"fixture-model": {"name": "Fixture", "tool_call": True}},
        }
        self.env = dict(
            os.environ,
            XDG_DATA_HOME=str(self.scratch / "data"),
            XDG_CONFIG_HOME=str(self.scratch / "config"),
            XDG_CACHE_HOME=str(self.scratch / "cache"),
            XDG_STATE_HOME=str(self.scratch / "state"),
            HARNESS_BIN_DIR=str(self.scratch / "bin"),
            OPENCODE_TEST_HOME=str(test_home),
            OPENCODE_DISABLE_MODELS_FETCH="true",
            NPM_CONFIG_OFFLINE="true",
            UV_CACHE_DIR=os.environ.get("UV_CACHE_DIR")
            or str(Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "uv"),
        )
        self.env.pop("OPENCODE_CONFIG", None)
        self.env.pop("OPENCODE_CONFIG_CONTENT", None)
        self.local_config = self.scratch / "config" / "opencode" / "opencode.jsonc"
        self.local_config.parent.mkdir(parents=True)
        self.local_config.write_text(
            json.dumps(
                {
                    "$schema": "https://opencode.ai/config.json",
                    "provider": {"fixture": provider},
                    "model": "fixture/fixture-model",
                    "small_model": "fixture/fixture-model",
                    "mcp": {
                        "machine-tool": {"type": "remote", "url": "http://127.0.0.1:1", "enabled": False}
                    },
                    "lsp": {"machine-server": {"disabled": True}},
                }
            )
        )
        self.launcher = self.scratch / "bin" / "harness"
        self.expect_code(self.command(ROOT / "install.sh"), 0)
        self.project = self.repository("project")

    def command(self, *args, cwd=None):
        return subprocess.run(
            args,
            cwd=cwd,
            env=self.env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=30,
        )

    def expect_code(self, command, status):
        self.assertEqual(command.returncode, status, command.stdout + command.stderr)
        return command

    def repository(self, name):
        repo = self.scratch / name
        repo.mkdir()
        self.expect_code(self.command("git", "init", "-q", cwd=repo), 0)
        (repo / "notes.txt").write_text("baseline notes\n")
        self.expect_code(self.command("git", "add", "notes.txt", cwd=repo), 0)
        self.expect_code(
            self.command(
                "git",
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=fixture@example.invalid",
                "commit",
                "-qm",
                "Initial project",
                cwd=repo,
            ),
            0,
        )
        return repo

    def task(self, content):
        path = self.project / "tasks" / "task.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"# Task\n\n{content}\n")
        return path

    def run_task(self, task, expected, cwd=None):
        return self.expect_code(
            self.command(self.launcher, "task-run", task, cwd=cwd or self.project), expected
        )

    def test_edit_formats_source_using_the_git_diff_or_the_full_file(self):
        examples = (
            (".py", "darker", "old=  [1,2]", "new=1", "new= [3,4]", "old = [1, 2]", "new = [3, 4]"),
            (
                ".cpp",
                "clang-format",
                "int old=  1;",
                "int value=2;",
                "int value=  3;",
                "int old = 1;",
                "int value = 3;",
            ),
        )
        available = [example for example in examples if shutil.which(example[1])]
        if not available:
            self.skipTest("Darker or clang-format is required for the formatting integration test")
        outside = self.scratch / "without git"
        outside.mkdir()
        (self.project / ".clang-format").write_text("BasedOnStyle: LLVM\n")
        (self.project / "ruff.toml").write_text("line-length = 80\n")

        def source_tool(project, tool, name, **arguments):
            self.expect_code(
                self.command(
                    self.launcher,
                    "debug",
                    "agent",
                    "engineering/coder",
                    "--tool",
                    tool,
                    "--params",
                    json.dumps({"filePath": name, **arguments}),
                    cwd=project,
                ),
                0,
            )

        for extension, _, old, baseline, edit, formatted_old, formatted_edit in available:
            with self.subTest(extension=extension):
                name = f"tracked file{extension}"
                tracked = self.project / name
                tracked.write_text(f"{old}\n\n\n{baseline}\n")
                self.expect_code(self.command("git", "add", "--", name, cwd=self.project), 0)
                self.expect_code(
                    self.command(
                        "git",
                        "-c",
                        "user.name=Fixture",
                        "-c",
                        "user.email=fixture@example.invalid",
                        "commit",
                        "-qm",
                        "Add tracked source",
                        cwd=self.project,
                    ),
                    0,
                )
                source_tool(self.project, "edit", name, oldString=baseline, newString=edit)
                self.assertEqual(tracked.read_text(), f"{old}\n\n\n{formatted_edit}\n")

                tracked.write_text(f"{old}\n\n\n{edit}\n")
                self.expect_code(self.command("git", "add", "--", name, cwd=self.project), 0)
                source_tool(self.project, "write", name, content=tracked.read_text())
                self.assertEqual(tracked.read_text(), f"{old}\n\n\n{formatted_edit}\n")

                new_name = f"new file{extension}"
                (outside / new_name).write_text(f"{old}\n{baseline}\n")
                for directory in (self.project, outside):
                    source_tool(directory, "write", new_name, content=f"{old}\n{edit}\n")
                    self.assertEqual(
                        (directory / new_name).read_text(), f"{formatted_old}\n{formatted_edit}\n"
                    )

                self.expect_code(self.command("git", "add", "--", new_name, cwd=self.project), 0)
                source_tool(self.project, "write", new_name, content=f"{old}\n{edit}\n")
                self.assertEqual(
                    (self.project / new_name).read_text(), f"{formatted_old}\n{formatted_edit}\n"
                )

    def test_rejects_task_from_another_repository(self):
        other = self.repository("other")
        result = self.run_task(self.task("FIXTURE_BLOCKED"), 2, cwd=other)
        self.assertIn("same Git worktree", result.stderr)
        self.assertFalse((self.scratch / "data" / "harness" / "runs").exists())

    def test_reinstall_after_opencode_and_mcp_startup(self):
        self.expect_code(self.command(self.launcher, "mcp", "list", cwd=self.project), 0)
        self.expect_code(self.command(ROOT / "install.sh"), 0)

    def test_git_mcp_exposes_read_only_tools_in_the_current_worktree(self):
        other = self.repository("another project")
        nested = self.project / "untracked"
        nested.mkdir()
        (nested / "new.txt").write_text("new path\n")
        (self.project / "notes.txt").unlink()
        release = self.launcher.resolve().parents[1]
        script = textwrap.dedent("""
            import asyncio
            import sys
            from mcp import ClientSession, StdioServerParameters, stdio_client
            from mcp.shared.exceptions import MCPError

            async def check():
                server = StdioServerParameters(
                    command=sys.executable, args=["-B", sys.argv[1]], cwd=sys.argv[2],
                )
                async with stdio_client(server) as (reader, writer), ClientSession(reader, writer) as session:
                    await session.initialize()
                    tools = (await session.list_tools()).tools
                    assert {tool.name for tool in tools} == {
                        "git_status", "git_diff", "git_diff_staged", "git_diff_unstaged",
                        "git_diff_summary", "git_log", "git_show", "git_branch", "git_remote",
                        "git_changed_files",
                    }
                    assert all(tool.annotations.read_only_hint for tool in tools)
                    result = await session.call_tool("git_changed_files", {})
                    assert result.structured_content == {"result": ["notes.txt", "untracked/new.txt"]}
                    try:
                        await session.call_tool("git_add", {"repo_path": sys.argv[3], "files": ["."]})
                    except MCPError as error:
                        assert error.error.code == -32602
                    else:
                        raise AssertionError("The server accepted a write tool")
                    foreign = await session.call_tool("git_status", {"repo_path": sys.argv[4]})
                    assert foreign.is_error, foreign

            asyncio.run(check())
        """)
        self.expect_code(
            self.command(
                "uv",
                "run",
                "--frozen",
                "--no-dev",
                "--project",
                release / "vendor/mcp-servers/src/git",
                "python",
                "-B",
                "-c",
                script,
                release / "bin/git_mcp.py",
                nested,
                self.project,
                other,
                cwd=self.project,
            ),
            0,
        )

    @unittest.skipUnless(shutil.which("clangd"), "clangd is required for the LSP integration test")
    def test_engineering_agents_can_find_a_cpp_definition(self):
        header = self.project / "definitions.hpp"
        header.write_text("inline int sentinel() { return 7; }\n")
        call = "int main() { return sentinel(); }"
        (self.project / "sample.cpp").write_text(f'#include "definitions.hpp"\n{call}\n')
        (self.project / "compile_flags.txt").write_text("-std=c++17\n")
        params = json.dumps(
            {
                "operation": "goToDefinition",
                "filePath": "sample.cpp",
                "line": 2,
                "character": call.index("sentinel") + 1,
            }
        )
        for definition in sorted((ROOT / "config/agents/engineering").glob("*.md")):
            with self.subTest(agent=definition.stem):
                result = self.expect_code(
                    self.command(
                        self.launcher,
                        "debug",
                        "agent",
                        f"engineering/{definition.stem}",
                        "--tool",
                        "lsp",
                        "--params",
                        params,
                        cwd=self.project,
                    ),
                    0,
                )
                self.assertIn(header.as_uri(), json.loads(result.stdout)["result"]["output"])

    def test_python_definition_uses_ty(self):
        executable = shutil.which("ty")
        if executable is None:
            self.skipTest("ty is required for the Python LSP integration test")
        command = self.launcher.parent / "ty"
        invocation = self.scratch / "ty-invocation"
        command.write_text(
            "#!/bin/sh\n"
            f"printf '%s\\n' \"$@\" > {shlex.quote(str(invocation))}\n"
            f'exec {shlex.quote(executable)} "$@"\n'
        )
        command.chmod(0o755)
        self.env["PATH"] = os.pathsep.join((str(command.parent), self.env["PATH"]))
        self.env.pop("OPENCODE_EXPERIMENTAL_LSP_TY", None)
        definitions = self.project / "definitions.py"
        definitions.write_text("def sentinel() -> int:\n    return 7\n")
        (self.project / "sample.py").write_text("from definitions import sentinel\nresult = sentinel()\n")
        (self.project / "pyproject.toml").write_text("[tool.ty]\n")
        result = self.expect_code(
            self.command(
                self.launcher,
                "debug",
                "agent",
                "engineering/coder",
                "--tool",
                "lsp",
                "--params",
                json.dumps(
                    {
                        "operation": "goToDefinition",
                        "filePath": "sample.py",
                        "line": 2,
                        "character": 10,
                    }
                ),
                cwd=self.project,
            ),
            0,
        )
        self.assertIn(definitions.as_uri(), json.loads(result.stdout)["result"]["output"])
        self.assertEqual(invocation.read_text().splitlines(), ["server"])

    def test_engineering_agent_tools_match_role_permissions(self):
        for definition in sorted((ROOT / "config/agents/engineering").glob("*.md")):
            with self.subTest(agent=definition.stem):
                result = self.expect_code(
                    self.command(
                        self.launcher,
                        "debug",
                        "agent",
                        f"engineering/{definition.stem}",
                        cwd=self.project,
                    ),
                    0,
                )
                agent = json.loads(result.stdout)
                tools = agent["tools"]
                self.assertIn({"permission": "*", "action": "deny", "pattern": "*"}, agent["permission"])
                self.assertIn(
                    {"permission": "harness_git_*", "action": "allow", "pattern": "*"}, agent["permission"]
                )
                self.assertTrue(tools["lsp"])
                self.assertEqual(tools["write"], definition.stem == "coder")
                self.assertEqual(tools["save_task"], definition.stem == "task-creator")
                self.assertTrue(tools["grep"])
                self.assertEqual(tools["bash"], definition.stem in {"coder", "tester"})
                self.assertEqual(
                    tools["task"], definition.stem in {"orchestrator", "autonomous-orchestrator"}
                )

    def test_task_creator_saves_tasks_without_git_and_rejects_symbolic_links(self):
        project = self.scratch / "project without git"
        project.mkdir()
        tasks = project / "tasks"

        def save(slug, mode, content="# Fixture task\n", status=0):
            return self.expect_code(
                self.command(
                    self.launcher,
                    "debug",
                    "agent",
                    "engineering/task-creator",
                    "--tool",
                    "save_task",
                    "--params",
                    json.dumps({"slug": slug, "content": content, "mode": mode}),
                    cwd=project,
                ),
                status,
            )

        save("first-task", "create")
        task = tasks / "first-task.md"
        self.assertEqual(task.read_text(), "# Fixture task\n")
        save("first-task", "create", status=1)
        save("first-task", "update", "# Revised task\n")
        self.assertEqual(task.read_text(), "# Revised task\n")
        save("../outside", "create", status=1)
        outside = self.scratch / "outside.md"
        outside.write_text("Outside file\n")
        (tasks / "alias.md").symlink_to(outside)
        save("alias", "update", status=1)
        self.assertEqual(outside.read_text(), "Outside file\n")
        tasks.rename(project / "original-tasks")
        tasks.symlink_to(self.scratch, target_is_directory=True)
        save("escaped", "create", status=1)
        self.assertFalse((self.scratch / "escaped.md").exists())

    def test_machine_config_and_installed_skill_references_are_available(self):
        user_settings = self.local_config.read_bytes()
        installed_config = self.launcher.resolve().parents[1] / "config"
        self.assertFalse(list(installed_config.glob("opencode.json*")))
        reference = installed_config / "skills/llvm-development/references/testing.md"
        for role in ("coder", "reviewer", "tester"):
            with self.subTest(role=role):
                result = self.expect_code(
                    self.command(
                        self.launcher,
                        "debug",
                        "agent",
                        f"engineering/{role}",
                        "--tool",
                        "read",
                        "--params",
                        json.dumps({"filePath": str(reference)}),
                        cwd=self.project,
                    ),
                    0,
                )
                self.assertIn("llvm-lit", json.loads(result.stdout)["result"]["output"])
        config = json.loads(
            self.expect_code(
                self.command(
                    self.launcher,
                    "debug",
                    "config",
                    cwd=self.project,
                ),
                0,
            ).stdout
        )
        self.assertEqual(config["model"], "fixture/fixture-model")
        self.assertIn("fixture", config["provider"])
        self.assertFalse(config["mcp"]["machine-tool"]["enabled"])
        self.assertTrue(config["lsp"]["machine-server"]["disabled"])
        self.assertEqual(config["default_agent"], "engineering/orchestrator")
        self.assertEqual(self.local_config.read_bytes(), user_settings)

    def test_runtime_overlay_accepts_caller_jsonc_overrides(self):
        self.env["OPENCODE_CONFIG_CONTENT"] = """{
          // Use a different default agent for this invocation.
          "default_agent": "engineering/task-creator",
          "mcp": {
            "override-tool": {"type": "remote", "url": "http://127.0.0.1:1", "enabled": false},
          },
        }"""
        config = json.loads(
            self.expect_code(
                self.command(
                    self.launcher,
                    "debug",
                    "config",
                    cwd=self.project,
                ),
                0,
            ).stdout
        )
        self.assertEqual(config["default_agent"], "engineering/task-creator")
        self.assertFalse(config["mcp"]["override-tool"]["enabled"])
        self.assertFalse(config["mcp"]["machine-tool"]["enabled"])

    def test_exit_code_tracks_structured_result(self):
        for marker, expected in (("FIXTURE_BLOCKED", 4), ("FIXTURE_PARTIAL", 3), ("FIXTURE_MALFORMED", 1)):
            with self.subTest(marker=marker):
                result = self.run_task(self.task(marker), expected)
                if expected == 1:
                    self.assertIn("JSON", result.stderr)
                    self.assertEqual(result.stderr.count("Resuming OpenCode session"), 1)
                    self.assertFalse(result.stdout)
                else:
                    self.assertEqual(
                        json.loads(result.stdout)["status"].upper(), marker.removeprefix("FIXTURE_")
                    )

    def test_parallel_runs_review_tracked_and_untracked_changes_in_isolation(self):
        task = self.task("FIXTURE_COMPLETE")
        (self.project / "notes.txt").write_text("uncommitted user notes\n")
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.run_task(task, 0), range(2)))
        worktrees = set()
        for result in results:
            final = json.loads(result.stdout)
            worktree = Path(final["worktree"])
            worktrees.add(worktree)
            self.assertEqual(final["changed_files"], ["deliverable.txt", "notes.txt"])
            self.assertEqual(final["reviewed_files"], ["deliverable.txt", "notes.txt"])
            self.assertEqual((worktree / "deliverable.txt").read_text(), "new result\n")
            self.assertEqual((worktree / "notes.txt").read_text(), "updated notes\n")
            self.assertEqual(json.loads((worktree.parent / "report.json").read_text()), final)
            self.assertTrue((worktree.parent / "opencode.db").is_file())
            self.assertIn(
                "Reviewed deliverable.txt and notes.txt.", (worktree.parent / "events.jsonl").read_text()
            )
        self.assertEqual(len(worktrees), 2)
        self.assertEqual((self.project / "notes.txt").read_text(), "uncommitted user notes\n")
        self.assertFalse((self.project / "deliverable.txt").exists())

    def test_rejects_completed_report_missing_changed_files(self):
        result = self.run_task(self.task("FIXTURE_UNREVIEWED"), 1)
        self.assertIn("reviewed file list", result.stderr)

    def test_autonomous_run_recovers_from_permission_request_and_early_stop(self):
        self.env["OPENCODE_CONFIG_CONTENT"] = json.dumps(
            {
                "agent": {"engineering/coder": {"permission": {"read": {"approval.txt": "ask"}}}},
            }
        )

        def cli(*args, status=0):
            return self.expect_code(self.command(self.launcher, *args, cwd=self.project), status)

        cli("run", "--agent", "engineering/task-creator", "FIXTURE_CREATE")
        task = self.project / "tasks/recover.md"
        self.assertIn("FIXTURE_INTERRUPTED", task.read_text())
        result = self.run_task(task, 0)
        final = json.loads(result.stdout)
        worktree = Path(final["worktree"])
        self.assertIn("permission requested: read (approval.txt); auto-rejecting", result.stderr)
        self.assertNotIn("permission requested: read (.env)", result.stderr)
        self.assertIn("Resuming", result.stderr)
        self.assertEqual((worktree / "deliverable.txt").read_text(), "reviewed result\n")
        self.assertEqual(final["changed_files"], final["reviewed_files"])
        events = [
            json.loads(line)
            for line in (worktree.parent / "events.jsonl").read_text().splitlines()
            if line.startswith("{")
        ]
        self.assertEqual(len({event["sessionID"] for event in events}), 1)
        self.assertEqual(
            [
                event["part"]["state"]["input"]["subagent_type"]
                for event in events
                if event["type"] == "tool_use" and event["part"]["tool"] == "task"
            ],
            [f"engineering/{role}" for role in ("coder", "tester", "reviewer") * 2],
        )

        run_id = final["run_id"]
        self.assertEqual(json.loads(cli("task-show", run_id).stdout)["report"], final)
        self.assertIn("reviewed result", cli("task-diff", run_id).stdout)
        notes = self.project / "notes.txt"
        original = notes.read_bytes()
        notes.write_text("local edits")
        cli("task-apply", run_id, status=1)
        self.assertEqual(notes.read_text(), "local edits")
        self.assertFalse((self.project / "deliverable.txt").exists())
        notes.write_bytes(original)
        cli("task-apply", run_id)
        self.assertEqual((self.project / "deliverable.txt").read_text(), "reviewed result\n")
        self.assertEqual(notes.read_bytes(), (worktree / "notes.txt").read_bytes())
        cli("task-clean", run_id)
        self.assertFalse(worktree.parent.exists())

    @unittest.skipUnless(shutil.which("tmux"), "tmux is required for the TUI integration test")
    def test_tui_continues_after_an_autonomous_permission_request(self):
        approval = {"permission": {"read": {"approval.txt": "ask"}}}
        self.env["OPENCODE_CONFIG_CONTENT"] = json.dumps(
            {
                "agent": {
                    f"engineering/{role}": approval for role in ("autonomous-orchestrator", "orchestrator")
                },
            }
        )
        socket = f"harness-test-{self.scratch.name.rsplit(' ', 1)[-1]}"
        tmux = ("tmux", "-L", socket, "-f", "/dev/null")
        self.addCleanup(self.command, *tmux, "kill-server")

        def wait_for_screen(role, expected):
            self.expect_code(
                self.command(
                    *tmux,
                    "new-session",
                    "-d",
                    "-x",
                    "120",
                    "-y",
                    "35",
                    "-s",
                    role,
                    self.launcher,
                    "--agent",
                    f"engineering/{role}",
                    "--prompt",
                    "FIXTURE_TUI",
                    cwd=self.project,
                ),
                0,
            )
            deadline = time.monotonic() + 25
            while time.monotonic() < deadline:
                pane = self.expect_code(
                    self.command(*tmux, "capture-pane", "-t", role, "-p", "-S", "-100"), 0
                )
                if expected in pane.stdout:
                    return
                time.sleep(0.25)
            self.fail(f"Expected {expected!r} in the {role} session.\n{pane.stdout}")

        wait_for_screen("orchestrator", "Allow once")
        wait_for_screen("autonomous-orchestrator", '"status": "Completed"')
        self.assertEqual((self.project / "deliverable.txt").read_text(), "new result\n")
        self.assertEqual((self.project / "notes.txt").read_text(), "updated notes\n")

    def test_invalid_release_cannot_replace_working_launcher(self):
        original = self.launcher.resolve()
        source = self.scratch / "alternate release"
        source.mkdir()
        shutil.copytree(ROOT / "bin", source / "bin")
        shutil.copytree(ROOT / "config", source / "config")
        git_source = Path("vendor/mcp-servers/src/git")
        shutil.copytree(
            ROOT / git_source, source / git_source, ignore=shutil.ignore_patterns(".venv", "__pycache__")
        )
        shutil.copy2(ROOT / "install.sh", source)
        version_file = source / "VERSION"
        version_file.write_text("9.0.0\n")
        incomplete = original.parents[2] / "9.0.0"
        incomplete.mkdir()
        self.expect_code(self.command(source / "install.sh"), 1)
        self.assertEqual(self.launcher.resolve(), original)
        version_file.write_text("9.0.1\n")
        self.expect_code(self.command(source / "install.sh"), 0)
        alternate = self.launcher.resolve()
        self.expect_code(self.command(ROOT / "install.sh"), 0)
        self.assertEqual(self.launcher.resolve(), original)
        (alternate.parents[1] / "bin" / "runtime_config.py").write_text("# Corrupted release\n")
        self.expect_code(self.command(source / "install.sh"), 1)
        self.assertEqual(self.launcher.resolve(), original)
