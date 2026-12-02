"""Build portable project navigation from the working tree."""
import json
import os
import re
import subprocess
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_from_bytes

from file_details import details
from obsidian_catalog import add_source_links, descriptions
from wiki_storage import WINDOWS, atomic_write, checked, git


def paths(root, store):
    exclude = "--iglob" if WINDOWS else "-g"
    args = ["rg", "--files", "--null", "--path-separator", "/", "--hidden", "--no-config", "--no-ignore-dot",
            "--no-ignore-exclude", "--no-ignore-global", "--no-ignore-parent", "--no-require-git",
            exclude, "!.git", exclude, "!/" + store.name]
    run = subprocess.run(args, cwd=root, stdout=subprocess.PIPE)
    if run.returncode not in (0, 1):
        raise ValueError("project inventory scan failed")
    return sorted((p for p in run.stdout.split(b"\0") if p), key=lambda p: (p.rpartition(b"/")[0], p))


def directory_tree(files):
    children = defaultdict(set)
    direct = Counter()
    root = Path(".")
    for raw in files:
        directory = Path(os.fsdecode(raw)).parent
        direct[directory] += 1
        while directory != root and directory not in children[directory.parent]:
            children[directory.parent].add(directory)
            directory = directory.parent
    lines = ["## ディレクトリ構成", "", "括弧内は各ディレクトリ直下のファイル数。", "", "```text",
             f"./ ({direct[root]})"]
    pending = [(root, "")]
    while pending:
        parent, prefix = pending.pop()
        if parent != root:
            last = prefix.endswith("    ")
            label = json.dumps(parent.name, ensure_ascii=False)[1:-1]
            lines.append(prefix[:-4] + ("└── " if last else "├── ") + f"{label}/ ({direct[parent]})")
        ordered = sorted(children[parent])
        for index in range(len(ordered) - 1, -1, -1):
            tail = "    " if index == len(ordered) - 1 else "│   "
            pending.append((ordered[index], prefix + tail))
    return lines + ["```"]


def write_catalog(catalog, previous, files, lines):
    counts = Counter(Path(os.fsdecode(path)).suffix.lower().lstrip(".") for path in files)
    no_extension = counts.pop("", 0)
    header = ["---", f"indexed_file_count: {len(files)}", f"no_extension_count: {no_extension}"]
    for extension, count in sorted(counts.items()):
        key = "." + extension if extension in {"updated_at", "indexed_file_count", "no_extension_count"} else extension
        key = json.dumps(key, ensure_ascii=False)
        header.append(f"{key}: {count}")
    body = "\n".join(lines) + "\n"
    prefix = "\n".join(header) + "\nupdated_at: "
    old_timestamp = re.search(r'^updated_at: "([^"\n]+)"$', previous, re.M)
    def render(timestamp):
        return prefix + json.dumps(timestamp) + "\n---\n\n" + body
    if old_timestamp and previous == render(old_timestamp[1]):
        return
    timestamp = datetime.now().astimezone().isoformat(timespec="microseconds")
    atomic_write(catalog, render(timestamp).encode(errors="backslashreplace"))


def refresh(store, name, *, obsidian_sources=False):
    root = store.parent
    ignore = checked(store / ".gitignore")
    existing = ignore.read_bytes() if ignore.exists() else b""
    if b"/.article-writer.lock" not in existing.splitlines():
        atomic_write(ignore, existing.rstrip(b"\n") + (b"\n" if existing else b"") + b"/.article-writer.lock\n")
    files = paths(root, store)
    evidence = details(root, files)
    catalog = checked(store / "FILES.md")
    previous = catalog.read_text(encoding="utf-8-sig") if catalog.exists() else ""
    notes = descriptions(previous)
    lines = ["# ファイル一覧", "", "各パスの後に、確認した担当と調査場面を記す。行番号は生成時の作業ツリーを基準とする。定義と相対 import は抽出できた例を示す。"]
    lines.extend(["", *directory_tree(files)])
    last = None
    for raw in files:
        path = os.fsdecode(raw)
        parent = Path(path).parent.as_posix()
        if parent != last:
            lines.extend(["", "## " + json.dumps(parent, ensure_ascii=False)[1:-1], ""])
            last = parent
        target = "../" + quote_from_bytes(raw, safe="/")
        label = json.dumps(Path(path).name, ensure_ascii=False)[1:-1]
        label = re.sub(r"([\\\[\]*_`<>])", r"\\\1", label)
        lines.append(f"- [{label}]({target})" + notes.get(target, ""))
        lines.extend("  - " + item for item in evidence[Path(path)])
    if obsidian_sources:
        lines = add_source_links("\n".join(lines) + "\n", name).splitlines()
    write_catalog(catalog, previous, files, lines)
    overview = checked(store / "OVERVIEW.md")
    if overview.exists():
        body = overview.read_text(encoding="utf-8-sig")
        body = re.sub(r"(?m)^indexed_file_count: \d+$", f"indexed_file_count: {len(files)}", body, count=1)
    else:
        revision = git(root, "rev-parse", "--short", "HEAD")
        fields = dict(project=name, summary="", components=[], stack=[], verified_at=None,
                      revision=revision or None, indexed_file_count=len(files))
        header = "\n".join(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in fields.items())
        body = f"---\n{header}\n---\n\n# {name}\n\n[ファイル一覧](FILES.md)\n"
    atomic_write(overview, body.encode())
    return [os.fsdecode(path) for path in files if not notes.get("../" + quote_from_bytes(path, safe="/"), "").strip()]
