import asyncio
import os
from pathlib import Path
import subprocess

from mcp.server.mcpserver import MCPServer
from mcp_server_git.server import READ_ONLY, create_server, reports_failures, validate_repo_path
from mcp_server_git.transport import run

from task_runner import changed_files, git_root


READ_TOOLS = {
    "git_status",
    "git_diff",
    "git_diff_staged",
    "git_diff_unstaged",
    "git_diff_summary",
    "git_log",
    "git_show",
    "git_branch",
    "git_remote",
}


async def main():
    # Status should leave the index alone, and inspecting a partial clone should stay local.
    os.environ.update(GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0")
    slot = int(os.environ.get("GIT_CONFIG_COUNT", "0"))
    os.environ.update(
        {
            f"GIT_CONFIG_KEY_{slot}": "core.fsmonitor",
            f"GIT_CONFIG_VALUE_{slot}": "false",
            "GIT_CONFIG_COUNT": str(slot + 1),
        }
    )
    try:
        root = git_root(Path.cwd())
    except subprocess.CalledProcessError:
        await run(MCPServer("harness-git", instructions="No Git worktree in the current directory."), "stdio")
        return

    server = create_server(root)
    for tool in await server.list_tools():
        if tool.name not in READ_TOOLS or not (tool.annotations and tool.annotations.read_only_hint):
            server.remove_tool(tool.name)
    for prompt in await server.list_prompts():
        server.remove_prompt(prompt.name)

    @server.tool(
        name="git_changed_files",
        description="List all staged, unstaged, deleted, and non-ignored untracked paths in the current worktree.",
        annotations=READ_ONLY,
    )
    @reports_failures
    def inventory() -> list[str]:
        return changed_files(validate_repo_path(root, root))

    await run(server, "stdio")


if __name__ == "__main__":
    asyncio.run(main())
