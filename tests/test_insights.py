"""使い捨ての登録先と Git リポジトリで拡張機能を検証する。"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
CLI = BASE / "scripts/wiki.py"
HOOK = BASE / "upstream/hooks/llm_wiki_session.py"
ID = "wiki/reference/login"


class Insights(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "demo"
        self.root.mkdir()
        self.hub = self.root.parent / "hub"
        self.file = self.root / "auth.py"
        self.file.write_text("v1")
        self.git("init", "-q")
        self.git("add", "auth.py")
        self.git(
            "-c",
            "user.name=local",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "v1",
        )
        self.cli("ensure")
        self.doc = {
            "category": "reference",
            "title": "サインイン",
            "question": "認証の仕組み",
            "body": "## 入口\nmode: old\n## 確認\n確認手順",
            "evidence": [{"source": "auth.py:1", "observation": "v1"}],
        }
        self.rev = self.cli("put", ID, "--input", "-", data=self.doc)["hash"]

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, text=True).strip()

    def cli(self, *args, data=None, fail=False):
        result = subprocess.run(
            [sys.executable, "-B", str(CLI), "--vault", str(self.hub), *args],
            cwd=self.root,
            input=json.dumps(data),
            text=True,
            capture_output=True,
            check=False,
        )
        if fail:
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("Traceback", result.stderr)
            return
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_templates(self):
        wiki = self.root / "project-wiki"
        for filename in ["INDEX.md", "OVERVIEW.md", "TOOLS.md", "FILES.md"]:
            self.assertTrue((wiki / filename).is_file())
        self.assertFalse(self.cli("ensure")["created"])
        for command, ident, template in [
            ("put", "wiki/reference/example", "article"),
            ("put", "wiki/tool/example", "tool"),
            ("failure", "wiki/troubleshooting/example", "failure"),
        ]:
            self.cli(
                command, ident, "--input", str(BASE / "assets" / (template + ".json"))
            )
        self.assertEqual(self.cli("get", "wiki/tool/example")["status"], "pending")
        self.assertEqual(self.cli("tools", "ツール名")["total"], 0)
        self.cli("checkpoint", "--input", str(BASE / "assets/checkpoint.json"))
        self.assertEqual(self.cli("resume")["saved"]["notes"]["done"], "完了した作業")
        self.assertFalse(self.cli("lint", "demo")["lint_findings"])

    def test_baseline(self):
        article = self.root / "project-wiki" / (ID + ".md")
        article.with_name("legacy.md").write_bytes(article.read_bytes())
        legacy = "wiki/reference/legacy"
        report = self.cli("audit", "--baseline")
        self.assertTrue(report["review"][legacy]["observed_only"])
        self.assertEqual(report["counts"], {"unchanged": 1, "unverified": 1})
        self.file.write_text("v2")
        self.assertEqual(self.cli("audit", "--baseline")["counts"], {"changed": 2})
        self.cli("verify", legacy, "--expect", self.rev)
        self.assertEqual(self.cli("get", legacy)["freshness"]["status"], "unchanged")

    def test_freshness(self):
        self.assertEqual(
            self.cli("get", ID)["freshness"]["commit"], self.git("rev-parse", "HEAD")
        )
        self.file.write_text("v2")
        self.cli("put", ID, "--input", "-", data=self.doc)
        self.assertEqual(self.cli("audit")["review"][ID]["changed"], ["auth.py"])
        self.cli("verify", ID, "--expect", "wrong", fail=True)
        self.cli("verify", ID, "--expect", self.rev, "--file", "../outside", fail=True)
        self.cli("verify", ID, "--expect", self.rev)
        self.assertEqual(self.cli("audit")["counts"], {"unchanged": 1})
        self.file.unlink()
        self.assertEqual(self.cli("get", ID)["freshness"]["status"], "changed")

    def test_search(self):
        self.cli("init", "common", "--shared")
        self.cli("put", "common", ID, "--input", "-", data=self.doc)
        found = self.cli("context", "login", "--lexical")
        self.assertEqual({r["topic"] for r in found["matches"]}, {"common", "demo"})
        self.assertEqual(
            self.cli("context", "login", "--local", "--lexical")["total"], 1
        )
        self.cli("context", "unknownXYZ", "--lexical")
        m = self.cli("metrics", "--tokens", "120", "--used", "demo/" + ID)
        self.assertEqual(
            (m["searches"], m["misses"], m["repeated"], m["reported_tokens"]),
            (3, 1, 1, 120),
        )
        self.assertEqual(m["used"]["demo/" + ID], 1)
        self.cli("archive", "topic", "common")
        self.assertEqual(self.cli("context", "login", "--lexical")["total"], 1)

    @unittest.skipUnless(
        (Path.home() / ".local/share/project-wiki/semantic/model.onnx").is_file(),
        "多言語モデル未導入",
    )
    def test_semantic(self):
        doc = dict(
            self.doc,
            title="パスワードを忘れたとき",
            question="パスワード再設定の手順",
            body="登録したメールアドレスから新しいパスワードを設定します。",
        )
        self.cli("put", ID + "2", "--input", "-", data=doc)
        query = "How to reset a forgotten password?"
        self.assertEqual(
            self.cli("context", query, "--lexical", "--no-metrics")["total"], 0
        )
        result = self.cli("context", query)
        self.assertEqual(result["mode"], "hybrid")
        self.assertEqual(result["matches"][0]["id"], ID + "2")
        self.assertEqual(self.cli("context", query)["matches"][0]["id"], ID + "2")
        self.assertGreater(self.cli("metrics")["output_tokens_o200k"], 0)

    def test_worktree(self):
        other = self.root.parent / "other"
        self.git("worktree", "add", "-q", "-b", "feature", str(other))
        (other / "auth.py").write_text("v2")
        root = self.root
        self.root = other
        self.assertEqual(self.cli("get", ID)["freshness"]["status"], "changed")
        self.root = root
        self.assertEqual(self.cli("get", ID)["freshness"]["status"], "unchanged")

    def test_roles(self):
        args = ("team", "--case", "task", "--role", "wiki")
        self.cli(*args, "--agent", "a", "--scope", "read")
        self.cli(*args, "--agent", "b", "--scope", "read", fail=True)
        self.cli(*args, "--release", "b", fail=True)
        self.assertEqual(self.cli(*args)["members"]["wiki"]["id"], "a")
        self.assertEqual(self.cli(*args, "--release", "a")["members"], {})

    def test_failure_and_maintenance(self):
        f = "wiki/troubleshooting/f"
        item = dict(self.doc, attempt="a", cause="b", fix="c", prevention="d")
        self.cli("failure", f, "--input", "-", data=item)
        self.assertIn("再発防止", self.cli("get", f)["body"])
        self.cli("put", ID + "2", "--input", "-", data=dict(self.doc, body="mode: new"))
        audit = self.cli("audit")
        self.assertTrue(audit["duplicates"])
        self.assertEqual(audit["conflicts"][0]["field"], "mode")
        self.cli("shelve", ID, "--expect", self.rev)
        self.cli("get", ID, fail=True)
        self.cli("unshelve", ID, "--expect", self.rev)
        args = ("split", ID, "--expect", self.rev)
        self.assertFalse(self.cli(*args)["applied"])
        self.assertTrue(self.cli(*args, "--apply")["applied"])
        self.assertIn("mode: old", self.cli("get", ID + "-part-1")["body"])
        self.assertFalse(self.cli("audit")["broken"])

    def test_session(self):
        def hook(event):
            return subprocess.check_output(
                [
                    sys.executable,
                    "-B",
                    str(HOOK),
                    "--hub",
                    str(self.hub),
                    "hook",
                    "--harness",
                    "codex",
                    "--event-name",
                    event,
                    "--if-enabled",
                ],
                input=json.dumps(
                    {
                        "session_id": "local",
                        "cwd": str(self.root),
                        "hook_event_name": event,
                    }
                ),
                cwd=self.root,
                text=True,
            )

        notes = {
            "done": "実装",
            "pending": "検証",
            "checks": "未実施",
            "issues": "なし",
            "next": "検証する",
        }
        self.cli("checkpoint", "--input", "-", data=notes)
        self.file.write_text("v2")
        hook("Stop")
        saved = self.cli("resume")["saved"]
        self.assertEqual(saved["notes"], notes)
        self.assertIn(" M auth.py", saved["snapshot"]["files"])
        self.assertIn(
            "wiki resume",
            json.loads(hook("SessionStart"))["hookSpecificOutput"]["additionalContext"],
        )
        self.git("checkout", "-qb", "elsewhere")
        self.assertFalse(self.cli("resume")["saved"])


if __name__ == "__main__":
    unittest.main()
