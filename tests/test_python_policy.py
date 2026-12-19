from pathlib import Path
import re
import subprocess
import tokenize
import unittest


ROOT = Path(__file__).resolve().parents[1]
SUPPRESSION = re.compile(r"\b(?:noqa|(?:ty|type)\s*:\s*ignore)\b", re.IGNORECASE)


def suppressions(path):
    with path.open("rb") as source:
        for token in tokenize.tokenize(source.readline):
            if token.type == tokenize.COMMENT and SUPPRESSION.search(token.string):
                yield f"{path.relative_to(ROOT)}:{token.start[0]}"


class PythonPolicyTests(unittest.TestCase):
    def test_no_diagnostic_suppressions(self):
        names = subprocess.check_output(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "*.py", "*.pyi"],
            cwd=ROOT,
        )
        paths = (ROOT / name for name in names.decode(errors="surrogateescape").split("\0") if name)
        violations = [line for path in paths if path.is_file() for line in suppressions(path)]
        self.assertEqual(violations, [], "Remove inline diagnostic suppressions")
