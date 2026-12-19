from pathlib import Path
import runpy
import shutil
import tempfile
import sys
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "bin"), *sys.path]):
    config = runpy.run_path(str(ROOT / "bin/runtime_config.py"))
    formatter = runpy.run_path(str(ROOT / "bin/format_source.py"))


class ConfigTests(unittest.TestCase):
    def test_jsonc_preserves_comment_markers_and_trailing_commas_in_strings(self):
        text = '{"url":"https://example.org/*x*/", // comment\n "value":",}", /* end */}'
        self.assertEqual(config["parse_overrides"](text), {"url": "https://example.org/*x*/", "value": ",}"})

    def test_reject_invalid_jsonc(self):
        for text in ("[]", '{"broken":', "/* comment"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                config["parse_overrides"](text)

    def test_missing_required_permission_block(self):
        for role, key in (("tester", "skill"), ("autonomous-orchestrator", "task")):
            with self.subTest(role=role), tempfile.TemporaryDirectory() as tmp:
                directory = Path(tmp)
                shutil.copytree(ROOT / "config/agents", directory / "agents")
                (directory / "skills").symlink_to(ROOT / "config/skills")
                config["check_declarations"](directory)
                agent = directory / "agents/engineering" / f"{role}.md"
                before, after = agent.read_text().split(f"  {key}:\n", 1)
                agent.write_text(before + "---" + after.split("---", 1)[1])
                with self.assertRaisesRegex(ValueError, f"{role} {key} permissions"):
                    config["check_declarations"](directory)

    def test_roles_and_skill_permissions_match_installed_references(self):
        roles = ROOT / "config/agents/engineering"
        for name in config["TASK_ROLES"]:
            self.assertTrue((roles / f"{name}.md").is_file(), name)
        for skill in config["LANGUAGE_SKILLS"]:
            directory = ROOT / "config/skills" / skill
            self.assertTrue((directory / "SKILL.md").is_file(), skill)
            self.assertTrue(list((directory / "references").glob("*.md")), skill)
            for role in ("coder", "reviewer"):
                self.assertIn(f"    {skill}: allow", (roles / f"{role}.md").read_text().splitlines())


class FormattingTests(unittest.TestCase):
    def test_single_line_insertion_and_deletion_ranges(self):
        diff = b"@@ -1 +1 @@\n@@ -3,0 +4,2 @@\n@@ -8,2 +9,0 @@\n+@@ -2 +3 @@"
        self.assertEqual(formatter["HUNK"].findall(diff), [(b"1", b""), (b"4", b"2"), (b"9", b"0")])
