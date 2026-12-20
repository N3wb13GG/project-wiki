"""Collect bounded, source-backed descriptions without executing project code."""
import ast
import json
import re


def identifier(expr):
    if isinstance(expr, ast.Name):
        return expr.id
    if isinstance(expr, ast.Attribute):
        parent = identifier(expr.value)
        return (parent + "." if parent else "") + expr.attr
    return ""


def function_body(fn):
    nodes = list(reversed(fn.body))
    while nodes:
        node = nodes.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            continue
        yield node
        nodes.extend(reversed(list(ast.iter_child_nodes(node))))


def describe(p, text):
    """Return a verifiable operation and its source line where available."""
    if p.suffix == ".py":
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError):
            return
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for ret in function_body(fn):
                if isinstance(ret, ast.Return) and isinstance(ret.value, ast.Call):
                    callee = identifier(ret.value.func)
                    if callee:
                        return f"`{fn.name}` の return 式が `{callee}` を呼び、その結果を返す。", ret.lineno
    if p.suffix in (".js", ".jsx", ".ts", ".tsx", ".mjs"):
        patterns = [
            (r"""^\s*(?:return\s+|(?:const|let)\s+\w+\s*=\s*)?(?:await\s+)?fetch\(\s*["'](/[\w./-]+)["']""",
             "HTTP リクエストの送信先に `{}` を指定する。"),
            (r"""^\s*(?:return\s*\(?\s*)?<([A-Z][\w.]*)[\s/>]""",
             "描画時に `<{}>` を使う。表示先のコンポーネントへの引き渡しをこの行で確認できる。"),
            (r"""^\s*return\s+(?:await\s+)?([\w$.]+)\(""", "return 式で `{}` を呼び、結果を呼び出し元に返す。"),
        ]
        for pat, fmt in patterns:
            for n, line in enumerate(text.splitlines(), 1):
                m = re.search(pat, line)
                if m:
                    return fmt.format(m[1]), n
    if p.suffix == ".sql":
        ops = dict(insert="行を追加",update="行を更新",delete="行を削除",alter="定義を変更",create="定義を作成",drop="定義を削除")
        for n, line in enumerate(text.splitlines(), 1):
            m = re.match(r"\s*(insert\s+into|update|delete\s+from|(?:alter|create(?:\s+or\s+replace)?|drop)\s+(?:table|function|index|view|schema|trigger))\s+(?:if\s+(?:not\s+)?exists\s+)?([a-z_][\w.]*)",line,re.I)
            if m:
                return f"SQL 文が `{m[2]}` の{ops[m[1].lower().split()[0]]}する。", n
    if p.name == "package.json":
        try:
            scripts = json.loads(text).get("scripts", {})
        except (ValueError, AttributeError):
            return
        if not isinstance(scripts, dict):
            return
        keys = [s for s in scripts if re.fullmatch(r"[\w:-]+", s)]
        if keys:
            return "npm run で起動する " + "、".join(f"`{s}`" for s in keys[:6]) + " のコマンドを定義する。", None
