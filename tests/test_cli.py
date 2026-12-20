"""実データに触れず、公開 CLI の入出力を一時プロジェクトで検証する。"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
CLI = BASE / "scripts/wiki.py"
HOOK = BASE / "upstream/hooks/llm_wiki_session.py"
ARTICLE = "wiki/reference/intro"


class CliTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        self.root = self.work / "sample"
        self.root.mkdir()
        self.hub = self.work / "hub"
        self.env = dict(
            os.environ,
            HOME=str(self.work),
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CONFIG_NOSYSTEM="1",
            GIT_TERMINAL_PROMPT="0",
            PYTHONUTF8="1",
        )
        self.git("init", "-q")
        (self.root / "app.py").write_text("version = 1\n", encoding="utf-8")
        self.doc = {
            "title": "導入",
            "category": "reference",
            "question": "起動方法は？",
            "body": "手順",
            "evidence": [{"source": "app.py:1", "observation": "初版"}],
        }

    def git(self, *args):
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=Example",
                "-c",
                "user.email=test@example.invalid",
                *args,
            ],
            cwd=self.root,
            env=self.env,
            check=True,
            capture_output=True,
        )

    def invoke(self, *args, cwd=None, data=None, error=False, script=CLI):
        vault = "--vault" if script == CLI else "--hub"
        result = subprocess.run(
            [sys.executable, "-B", str(script), vault, str(self.hub), *args],
            input=data if isinstance(data, str) else json.dumps(data),
            cwd=cwd or self.root,
            text=True,
            encoding="utf-8",
            capture_output=True,
            env=self.env,
            check=False,
            timeout=25,
        )
        self.assertNotIn("Traceback", result.stderr, result.stderr)
        self.assertEqual(
            result.returncode != 0, error, (args, result.stdout, result.stderr)
        )
        return result.stdout.strip()

    def cli(self, *args, **kwargs):
        return json.loads(self.invoke(*args, **kwargs))

    def init(self):
        self.assertTrue(self.cli("ensure")["created"])
        return self.root / "project-wiki"

    def put(self, doc, ident=ARTICLE, *args):
        return self.cli("put", ident, "--input", "-", *args, data=doc)["hash"]

    def test_worktree_and_clone_subdirectories(self):
        for subdir in ("api", "ui"):
            directory = self.root / subdir
            directory.mkdir()
            (directory / "entry.py").write_text("value = 1\n", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-qm", "fixture")
        linked = self.work / "linked"
        clone = self.work / "clone"
        self.git("worktree", "add", "-qb", "review", str(linked))
        self.git("clone", "-q", str(self.root), str(clone))
        self.cli("init", "api", "--project-root", str(self.root / "api"))
        self.invoke("where", cwd=self.root / "ui", error=True)
        self.cli("init", "ui", "--project-root", str(self.root / "ui"))
        for path in (linked, clone):
            self.assertEqual(self.cli("where", cwd=path / "api")["topic"], "api")
            self.assertFalse(self.cli("ensure", cwd=path / "ui")["created"])
            self.assertEqual(
                self.invoke("find", "value", "-rn", "in", ".", cwd=path / "api"),
                "entry.py:1",
            )
            current = self.cli("resume", cwd=path / "ui")["current"]
            self.assertEqual(current["root"], str(path / "ui"))
        nested = self.root / "ui" / "separate"
        self.git("init", "-q", str(nested))
        self.invoke("where", cwd=nested, error=True)

    def test_catalog_search_and_trace(self):
        pkg = self.root / "pkg"
        pkg.mkdir()
        (pkg / "one.py").write_text("from . import two\n", encoding="utf-8")
        (pkg / "two.py").write_text("from .three import answer\n", encoding="utf-8")
        (pkg / "three.py").write_text("answer = 1\n", encoding="utf-8")
        (self.root / ".gitignore").write_text("ignored.py\n", encoding="utf-8")
        (self.root / "ignored.py").write_text("answer = 2\n", encoding="utf-8")
        self.init()
        self.assertEqual(
            self.invoke("find", "ANSWER", "-rin", "in", "pkg").splitlines(),
            ["pkg/three.py:1", "pkg/two.py:1"],
        )
        self.assertEqual(
            self.invoke("refs", "from", "pkg/one.py", "-n"),
            "pkg/one.py:1 -> pkg/two.py",
        )
        self.assertEqual(self.invoke("refs", "to", "pkg/two.py", "-n"), "pkg/one.py:1")
        self.assertEqual(
            self.invoke("trace", "pkg/one.py", "pkg/three.py", "-n").splitlines(),
            ["pkg/one.py:1 -> pkg/two.py", "pkg/two.py:1 -> pkg/three.py"],
        )
        self.assertEqual(
            self.invoke("find", "answer", "-r", "in", "../", error=True), "ERR SCOPE"
        )
        self.assertEqual(
            self.invoke("find", "answer", "-r", "--limit", "1").splitlines()[-1], "MORE"
        )

    def test_no_catalog_excludes_ignored_content(self):
        (self.root / ".gitignore").write_text("private.py\n", encoding="utf-8")
        (self.root / "private.py").write_text("unlisted_material", encoding="utf-8")
        sub = self.root / "src"
        sub.mkdir()
        (sub / "private.py").write_text("unlisted_material", encoding="utf-8")
        (sub / "visible.py").write_text("public_material", encoding="utf-8")
        self.assertEqual(self.invoke("find", "unlisted_material", "-r"), "NONE")
        self.assertEqual(
            self.invoke("find", "unlisted_material", "-r", "in", "src"), "NONE"
        )
        self.assertEqual(
            self.invoke("find", "public_material", "in", "src"), "src/visible.py"
        )
        self.assertEqual(
            self.invoke("find", "unlisted_material", "in", "private.py"), "private.py"
        )
        self.assertEqual(
            self.invoke("find", "core", "in", ".git/config", error=True), "ERR SCOPE"
        )

    def test_tools_match_get_and_lint(self):
        store = self.init()
        ident = "wiki/tool/build"
        use = {
            "purpose": "ビルド",
            "when": "配布時",
            "environment": "テスト",
            "example": "make",
        }
        tool = dict(self.doc, category="tool", uses=[use])
        rev = self.put(tool, ident)
        (self.root / "app.py").write_text("version = 2\n", encoding="utf-8")
        single = self.cli("tools", "ビルド", "--with-article")
        self.assertEqual(single["article"], self.cli("get", ident))
        self.assertEqual(single["matches"][0]["freshness"]["status"], "changed")
        rev = self.put(
            dict(tool, uses=[use, dict(use, purpose="再ビルド")]),
            ident,
            "--expect",
            rev,
        )
        self.assertNotIn(
            "article", self.cli("tools", "ビルド", "--limit", "1", "--with-article")
        )
        self.put(dict(tool, status="pending", uses=[]), ident, "--expect", rev)
        self.assertEqual(self.cli("tools", "ビルド")["total"], 0)
        self.assertNotIn("make", (store / "TOOLS.md").read_text(encoding="utf-8"))
        path = store / (ident + ".md")
        path.write_text(
            path.read_text(encoding="utf-8").replace(
                'wiki_status: "pending"', 'wiki_status: "active"'
            ),
            encoding="utf-8",
        )
        self.assertTrue(self.cli("lint", "sample", error=True)["lint_findings"])

    def test_archive_reserved_names(self):
        for name in ("archived.json", "hub"):
            self.invoke("init", name, "--project-root", str(self.root), error=True)
        self.assertFalse((self.hub / "projects.json").exists())
        self.invoke("init", "hub", "--shared", error=True)

    def test_archive_and_export(self):
        self.assertEqual(self.cli("archive", "list")["archived"], [])
        self.assertFalse(self.hub.exists())
        self.init()
        self.put(dict(self.doc, body="確認済み <script>unsafe()</script>"))
        self.cli("archive", "complete", "sample")
        self.assertEqual(self.cli("archive", "auto")["eligible"], ["sample"])
        self.assertFalse(self.cli("where")["archived"])
        self.cli("archive", "auto", "--apply")
        self.assertTrue(self.cli("where")["archived"])
        self.assertFalse(self.cli("lint")["checked"])
        self.cli("archive", "restore", "sample")
        self.assertFalse(self.cli("where")["archived"])
        out = self.work / "article.html"
        self.invoke("export-html", "sample", ARTICLE, "--output", str(out))
        html = out.read_text(encoding="utf-8")
        self.assertIn("確認済み", html)
        self.assertNotIn("<script>unsafe()", html)
        self.invoke("export-html", "sample", ARTICLE, "--output", str(out), error=True)
        self.assertEqual(out.read_text(encoding="utf-8"), html)

    def test_team_lookup_is_read_only(self):
        self.init()
        self.assertEqual(self.cli("team", "--case", "example")["members"], {})
        self.assertFalse((self.hub / ".insights").exists())

    def test_schema_and_retract(self):
        store = self.init()
        token = "ghp_" + "A" * 36
        self.invoke("schema", "--input", "-", data="## ルール\n" + token)
        self.assertNotIn(token, self.invoke("schema"))
        self.assertIn("SCHEMA.MD", (store / "INDEX.md").read_text(encoding="utf-8"))
        legacy = store / "legacy.txt"
        legacy.write_text(token, encoding="utf-8")
        self.assertEqual(self.cli("retract")["matches"], 1)
        self.assertEqual(legacy.read_text(encoding="utf-8"), token)
        self.assertEqual(self.cli("retract", "--apply")["files_to_write"], 1)
        self.assertEqual(legacy.read_text(encoding="utf-8"), "REDACTED")
        self.assertEqual(self.cli("retract")["matches"], 0)

    def test_hook_private_fields(self):
        self.git(
            "remote",
            "add",
            "origin",
            "https://fixture:fakePassword@example.invalid/proj.git?token=fakeQuery",
        )
        self.init()
        for event in ("PostToolUse", "Stop"):
            self.invoke(
                "hook",
                "--harness",
                "codex",
                "--event-name",
                event,
                script=HOOK,
                data={
                    "session_id": "fixture",
                    "cwd": str(self.root),
                    "tool_name": "Bash",
                    "tool_input": {"command": "echo syntheticPrivateText"},
                    "arguments": "syntheticPrivateArgs",
                    "last_assistant_message": "syntheticPrivateReply",
                },
            )
        root = self.hub / ".sessions"
        self.assertTrue(list(root.rglob("*.md")))
        for p in root.rglob("*"):
            if p.is_file():
                data = p.read_text(encoding="utf-8")
                for marker in ("fakePassword", "fakeQuery", "syntheticPrivate"):
                    self.assertFalse(marker in data, p.relative_to(root))

    def test_verify_missing_previous_file_preserves_warning(self):
        self.init()
        rev = self.put(self.doc)
        extra = self.root / "extra.py"
        extra.write_text("extra", encoding="utf-8")
        args = ("verify", ARTICLE, "--expect", rev, "--file", "extra.py")
        self.cli(*args)
        extra.rename(self.root / "renamed.py")
        self.invoke(*args, error=True)
        self.invoke("verify", ARTICLE, "--expect", rev, error=True)
        self.assertEqual(self.cli("get", ARTICLE)["freshness"]["changed"], ["extra.py"])

    def test_split_history_conflict(self):
        store = self.init()
        rev = self.put(dict(self.doc, body="## 一\n本文1\n## 二\n本文2"))
        backup = store / "raw" / "article-history" / (rev + ".md")
        backup.parent.mkdir(parents=True)
        backup.write_text("previous record", encoding="utf-8")
        self.invoke("split", ARTICLE, "--expect", rev, "--apply", error=True)
        self.assertEqual(backup.read_text(encoding="utf-8"), "previous record")
        self.assertEqual([d["id"] for d in self.cli("list")], [ARTICLE])

    def test_edit_preserves_unverified_sources(self):
        self.init()
        rev = self.put(self.doc)
        (self.root / "app.py").write_text("v2", encoding="utf-8")
        updated = dict(self.doc, title="タイトルだけ変更")
        rev = self.put(updated, ARTICLE, "--expect", rev)
        self.assertEqual(self.cli("get", ARTICLE)["freshness"]["status"], "changed")
        self.cli("verify", ARTICLE, "--expect", rev)
        self.assertEqual(self.cli("get", ARTICLE)["freshness"]["status"], "unchanged")
        self.invoke(
            "put",
            ARTICLE,
            "--expect",
            "obsolete",
            "--input",
            "-",
            data=updated,
            error=True,
        )

    def test_audit_ignores_code_samples(self):
        self.init()
        self.put(
            dict(
                self.doc,
                body="`[記述例](missing.md)`\n\n~~~md\n[例](missing.md)\n[[other]]\n~~~\n\n[未作成](todo.md#見出し)",
            )
        )
        self.put(
            dict(self.doc, title="関連", body="[[導入#項目|手順]]"),
            "wiki/reference/other",
        )
        audit = self.cli("audit")
        self.assertEqual(audit["broken"], [[ARTICLE, "wiki/reference/todo"]])
        self.assertEqual(audit["orphans"], ["wiki/reference/other"])

    def test_split_does_not_duplicate_private_material(self):
        store = self.init()
        self.put(dict(self.doc, body="## 一\n手順\n## 二\n次"))
        path = store / (ARTICLE + ".md")
        path.write_text(
            path.read_text(encoding="utf-8").replace("手順", "ghp_" + "Z" * 36),
            encoding="utf-8",
        )
        rev = self.cli("get", ARTICLE)["hash"]
        self.invoke("split", ARTICLE, "--expect", rev, "--apply", error=True)
        self.assertFalse((store / "raw" / "article-history").exists())
        self.assertEqual(len(self.cli("list")), 1)

    def test_no_metrics_and_inventory_rebuild(self):
        (self.root / "package.json").write_text('{"scripts":null}', encoding="utf-8")
        store = self.init()
        self.put(self.doc)
        files = store / "FILES.md"
        original = files.read_text(encoding="utf-8")
        files.write_text(
            original.replace("](../app.py)", "](../app.py) — 確認用のソース"),
            encoding="utf-8",
        )
        self.cli("index", "sample")
        self.assertIn("確認用のソース", files.read_text(encoding="utf-8"))
        report = self.cli("context", "導入", "--lexical", "--no-metrics")
        self.assertEqual(report["total"], 1)
        self.assertFalse((self.hub / ".insights/sample/metrics.json").exists())

    def test_failed_init_is_recoverable(self):
        # 途中でカタログの作成に失敗したら、再試行で初期化済みと誤認しない。
        store = self.root / "project-wiki"
        store.mkdir()
        (store / "FILES.md").write_text("---\ninvalid", encoding="utf-8")
        self.invoke("ensure", error=True)
        self.assertFalse((self.hub / "projects.json").exists())
        self.invoke("ensure", error=True)
        (store / "FILES.md").write_text("# ファイル一覧", encoding="utf-8")
        self.cli("ensure")
        self.assertTrue((store / "INDEX.md").is_file())
        self.assertTrue((self.hub / "INDEX.md").is_file())


if __name__ == "__main__":
    unittest.main()
