import { constants } from "node:fs"
import { link, lstat, mkdir, mkdtemp, open, rename, rm, writeFile } from "node:fs/promises"
import { join } from "node:path"

export default {
  description: "Save an English Markdown task in the project tasks directory, creating the directory when needed.",
  args: {
    slug: { type: "string", description: "Task slug in lowercase letters, digits, and hyphens, without an extension." },
    content: { type: "string", description: "The complete Markdown task." },
    mode: { type: "string", enum: ["create", "update"], description: "Create a new task or replace an existing task the user asked to revise." },
  },
  async execute({ slug, content, mode }, context) {
    if (typeof slug !== "string" || slug !== slug.trim() || slug.length > 100 ||
        !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(slug)) {
      throw new Error("Provide a task slug in lowercase letters, digits, and hyphens.")
    }
    if (typeof content !== "string" || !content.trim() || !["create", "update"].includes(mode)) {
      throw new Error("Provide non-empty Markdown and choose create or update.")
    }
    const relative = `tasks/${slug}.md`
    await context.ask({ permission: "save_task", patterns: [relative], always: [relative], metadata: { path: relative } })

    const root = context.worktree === "/" ? context.directory : context.worktree
    const tasks = join(root, "tasks")
    if (mode === "create") await mkdir(tasks, { recursive: true })
    const directory = await open(tasks, constants.O_RDONLY | constants.O_DIRECTORY | constants.O_NOFOLLOW)
    try {
      // Anchor every file operation to the opened directory on Linux.
      const anchor = `/proc/self/fd/${directory.fd}`
      const destination = join(anchor, `${slug}.md`)
      let permissions = 0o644
      if (mode === "update") {
        const existing = await lstat(destination)
        if (!existing.isFile()) throw new Error("The task must be a regular Markdown file.")
        permissions = existing.mode & 0o777
      }

      const staging = await mkdtemp(join(anchor, ".task-"))
      try {
        const draft = join(staging, "draft.md")
        await writeFile(draft, content, { encoding: "utf8", mode: permissions, flag: "wx" })
        if (mode === "create") {
          await link(draft, destination)
        } else {
          await rename(draft, destination)
        }
      } finally {
        await rm(staging, { recursive: true })
      }
    } finally {
      await directory.close()
    }
    return `Saved ${relative}`
  },
}
