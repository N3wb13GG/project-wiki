"""Source locations and relative imports for the project file inventory."""
from file_flow import describe
import ast
from collections import defaultdict
import os
from pathlib import Path
import re
import stat
from urllib.parse import quote_from_bytes

from wiki_storage import WINDOWS, checked

CONFIG = {
    ".gitignore": "Git と Wiki のファイル一覧に適用する除外パターン。",
    ".gitattributes": "パス別の改行・差分処理など、Git の属性指定。",
    ".dockerignore": "コンテナのビルド時に送信するファイルの除外設定。",
    ".env.example": "起動前に設定する環境変数のひな型。",
    "Dockerfile": "コンテナイメージの構築手順と実行環境。",
    "package.json": "npm の依存関係と開発・ビルド用スクリプトの定義。",
    "package-lock.json": "npm が解決した依存バージョンと整合性情報。依存更新時に確認する。",
    "requirements.txt": "Python 環境にインストールする依存パッケージの一覧。",
    "README.md": "このディレクトリの目的や利用方法を調べる入口。",
    "LICENSE.md": "利用・再配布時に確認するライセンス文書。",
    "vite.config.ts": "Vite のプラグインとビルド設定。",
    "react-router.config.ts": "React Router のビルドと実行方式の設定。",
}
JS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")
DECL = re.compile(r"^(?:export\s+(?:default\s+)?)?(?:async\s+)?(?:function\s*\*?|class|interface|type|export\s+const)\s+([\w$]+)")
IMPORT = re.compile(r"""^\s*import\s+(?:[^;'"\n]*?\s+from\s*)?['"](\.[^'"]*)['"]""")
DDL = re.compile(r"^\s*(?:create(?:\s+or\s+replace)?|alter|drop)\s+(?:table|function|view|index|trigger)\s+(?:if\s+(?:not\s+)?exists\s+)?([a-z_][\w.]*)", re.I)


def source(root, path):
    try:
        target = root / path
        if WINDOWS:
            checked(target)
            flags = os.O_RDONLY | os.O_BINARY
        else:
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        fd = os.open(target, flags)
        with os.fdopen(fd, "rb") as f:
            if stat.S_ISREG(os.fstat(fd).st_mode):
                return f.read(262144).decode("utf-8", "replace")
    except (OSError, ValueError):
        pass
    return ""


def observations(path, text):
    """Yield (line, declaration, local module path) for supported syntax."""
    if path.suffix == ".py":
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError):
            return
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                yield node.lineno, node.name, None
            elif isinstance(node, ast.ImportFrom) and node.level and node.module:
                base = Path("../" * (node.level - 1)) / node.module.replace(".", "/")
                yield node.lineno, None, str(base)
        return
    in_comment = False
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if in_comment or line.startswith("/*"):
            in_comment = "*/" not in line
            continue
        match = (DDL if path.suffix == ".sql" else DECL).match(line)
        if match:
            yield n, match[1], None
        if path.suffix in JS and (match := IMPORT.match(line)):
            yield n, None, match[1]


def link(path, line, label):
    url = "../" + quote_from_bytes(os.fsencode(path.as_posix()), safe="/")
    label = label.replace("[", "\\[").replace("]", "\\]").replace("\n", "\\n")
    return f"[{label} L{line}]({url}#L{line})"


def details(root, files):
    paths = {Path(os.fsdecode(p)) for p in files}
    entries = defaultdict(list)
    uses = defaultdict(list)
    for p in sorted(paths):
        if p.name in CONFIG:
            entries[p].append("ファイルの規約上の役割　" + CONFIG[p.name])
        if p.suffix not in (*JS, ".py", ".sql") and p.name != "package.json":
            continue
        definitions = []
        text = source(root, p)
        flow = describe(p, text)
        if flow:
            message, line = flow
            entries[p].append("処理例　" + message + (" " + link(p, line, "実装") if line else ""))
        if p.name == "routes.ts" and "@react-router/dev/routes" in text:
            for line_no, line in enumerate(text.splitlines(), 1):
                route = re.match(r"""^\s*(?:route\(["']([^"']+)["'],\s*|index\()["']([^"']+)["']""", line)
                if route:
                    target = p.parent / route[2]
                    if target in paths:
                        url = "/" + (route[1] or "")
                        entries[target].append("ルート設定　" + link(p, line_no, url))
        for n, name, module in observations(p, text):
            if name and len(definitions) < 4:
                definitions.append(link(p, n, name))
            if module:
                base = os.path.normpath(p.parent / module)
                tails = (".py", "/__init__.py") if p.suffix == ".py" else ("", *JS, *("/index" + ext for ext in JS))
                target = next((Path(base + tail) for tail in tails if Path(base + tail) in paths), None)
                if target and len(uses[target]) < 3:
                    uses[target].append(link(p, n, p.as_posix()))
        if definitions:
            label = "SQL の変更対象例" if p.suffix == ".sql" else "ソース内の定義例"
            entries[p].append(label + "　" + "、".join(definitions))
    for target, callers in uses.items():
        entries[target].append("相対 import の記述箇所　" + "、".join(callers))
    return entries
