"""案内のシェル例と、親・担当の間で共有する報告形式を確認する。"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]


def read(path):
    return (BASE / path).read_text(encoding="utf-8")


class GuidanceTest(unittest.TestCase):
    @unittest.skipUnless(
        sys.platform.startswith("linux") and shutil.which("bash"), "Linux の導入例"
    )
    def test_install_linux(self):
        blocks = re.findall(r"```bash\n(.*?)\n```", read("INSTALL.md"), re.DOTALL)
        (install,) = [s for s in blocks if "project-wiki.zip" in s]
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            env = {"HOME": tmp, "TMPDIR": tmp, "PATH": os.environ["PATH"]}
            target = home / ".codex/skills/project-wiki"
            with zipfile.ZipFile(home / "project-wiki.zip", "w") as archive:
                archive.writestr("project-wiki/SKILL.md", "new")
                archive.writestr("project-wiki/scripts/wiki.py", "fixture")

            def run():
                return subprocess.run(
                    ["bash", "-c", install],
                    cwd=home,
                    env=env,
                    capture_output=True,
                    timeout=15,
                    check=False,
                )

            result = run()
            self.assertEqual(result.returncode, 0, result.stderr)
            skill = target / "SKILL.md"
            self.assertEqual(skill.read_bytes(), b"new")
            skill.write_bytes(b"existing")
            (target / "custom.md").write_bytes(b"keep")
            result = run()
            self.assertEqual(result.returncode, 1)
            self.assertIn("未更新".encode(), result.stderr)
            self.assertEqual(skill.read_bytes(), b"existing")
            self.assertEqual((target / "custom.md").read_bytes(), b"keep")
            self.assertFalse((target / "project-wiki").exists())
            env["CODEX_HOME"] = str(home / "another")
            link = home / "another/skills/project-wiki"
            link.parent.mkdir(parents=True)
            link.symlink_to(home / "missing")
            self.assertNotEqual(run().returncode, 0)
            self.assertTrue(link.is_symlink())

    def test_explicit_requirements(self):
        for path in ("SKILL.md", "INSTALL.md"):
            with self.subTest(path=path):
                rule = next(
                    (
                        line
                        for line in read(path).splitlines()
                        if "明示" in line and "実行環境" in line
                    ),
                    "",
                )
                for word in ("モデル", "担当", "停止", "原因", "代替案", "親"):
                    self.assertIn(word, rule)

    def test_tools_response(self):
        for path in ("README.md", "assets/claude/project-wiki-tools.md"):
            with self.subTest(path=path):
                text = read(path)
                self.assertNotRegex(text, "第[3３三]欄")
                self.assertIn("ステータス | 結果", text)
                for status in ("OK", "FAIL", "BLOCKED"):
                    self.assertRegex(text, rf"`{status} \| [^`\n]+`")
                self.assertIn("OK | 3000, 8080", text)
                self.assertRegex(text, r"\nOK \|\n[^\n]+\n[^\n]+\n```")


if __name__ == "__main__":
    unittest.main()
