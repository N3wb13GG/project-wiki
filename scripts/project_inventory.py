"""Build portable project navigation from the working tree."""
import json
import os
import re
import subprocess
from collections import Counter, defaultdict
from datetime import datetime
from itertools import groupby
from pathlib import Path
from urllib.parse import quote_from_bytes

from file_details import details
from obsidian_catalog import FILE_NAME, GROUP_NOTE, add_source_links, descriptions
from wiki_storage import WINDOWS, atomic_write, checked, git


def scan_args(store):
    exclude = "--iglob" if WINDOWS else "-g"
    return ["rg", "--files", "--null", "--path-separator", "/", "--hidden", "--no-config", "--no-ignore-dot",
            "--no-ignore-exclude", "--no-ignore-global", "--no-ignore-parent", "--no-require-git",
            exclude, "!.git", exclude, "!/" + store.name]


def paths(root, store):
    run = subprocess.run(scan_args(store), cwd=root, stdout=subprocess.PIPE, check=False)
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


def navigation_dates(text):
    """Remove managed day fields from the frontmatter for content comparison."""
    if not text.startswith("---\n"):
        return {}, text
    end = re.search(r"(?m)^---[ \t]*$", text[4:])
    if not end:
        raise ValueError("unclosed navigation frontmatter")
    header = text[4:4 + end.start()]
    pattern = r"(?m)^(created|updated):[ \t]*[\"']?(\d{4}-\d{2}-\d{2})[\"']?[ \t]*\n"
    values = dict(re.findall(pattern, header))
    return values, "---\n" + re.sub(pattern, "", header) + text[4 + end.start():]


def write_dated_navigation(path, text):
    previous = path.read_text(encoding="utf-8-sig") if path.exists() else ""
    old_dates, old_content = navigation_dates(previous)
    _, content = navigation_dates(text)
    today = datetime.now().date().isoformat()
    prior_day = datetime.fromtimestamp(path.stat().st_mtime).date().isoformat() if previous else today
    created = old_dates.get("created", prior_day)
    updated = old_dates.get("updated", prior_day) if content == old_content else today
    dates = f"created: {created}\nupdated: {max(created, updated)}\n"
    if content.startswith("---\n"):
        rendered = "---\n" + dates + content[4:]
    else:
        rendered = "---\n" + dates + "---\n" + content
    atomic_write(path, rendered.encode(errors="backslashreplace"))


def write_catalog(catalog, previous, files, lines):
    counts = Counter(Path(os.fsdecode(path)).suffix.lower().lstrip(".") for path in files)
    no_extension = counts.pop("", 0)
    header = ["---", f"indexed_file_count: {len(files)}", f"no_extension_count: {no_extension}"]
    for extension, count in sorted(counts.items()):
        key = "." + extension if extension in {"created", "updated", "updated_at", "indexed_file_count", "no_extension_count"} else extension
        key = json.dumps(key, ensure_ascii=False)
        header.append(f"{key}: {count}")
    body = "\n".join(lines) + "\n"
    prefix = "\n".join(header) + "\nupdated_at: "
    old_timestamp = re.search(r'^updated_at: "([^"\n]+)"$', previous, re.M)
    def render(timestamp):
        return prefix + json.dumps(timestamp) + "\n---\n\n" + body
    if old_timestamp and navigation_dates(previous)[1] == render(old_timestamp[1]):
        write_dated_navigation(catalog, render(old_timestamp[1]))
        return
    timestamp = datetime.now().astimezone().isoformat(timespec="microseconds")
    write_dated_navigation(catalog, render(timestamp))


def refresh_catalog(root, catalog, name, files, obsidian_sources):
    previous = catalog.read_text(encoding="utf-8-sig") if catalog.exists() else ""
    notes = descriptions(previous)
    rows = []
    for raw in files:
        path = Path(os.fsdecode(raw))
        target = "../" + quote_from_bytes(raw, safe="/")
        note = notes.get(target, "")
        # Only group descriptions that can be expanded losslessly.
        template = note.replace(path.name, FILE_NAME) if note.startswith(" — ") and FILE_NAME not in note else None
        rows.append((path, target, note, template))
    missing = [raw for raw, row in zip(files, rows) if not row[2].strip()]
    evidence = details(root, files) if missing else {}
    lines = ["# ファイル一覧", "", *directory_tree(files)]
    for parent, directory in groupby(rows, key=lambda row: row[0].parent):
        lines.extend(["", "## " + json.dumps(parent.as_posix(), ensure_ascii=False)[1:-1], ""])
        for template, group in groupby(directory, key=lambda row: row[3]):
            members = list(group)
            shared = template is not None and len(members) > 1
            if shared:
                lines.append(GROUP_NOTE + template)
            for path, target, note, _ in members:
                label = json.dumps(path.name, ensure_ascii=False)[1:-1]
                label = re.sub(r"([\\\[\]*_`<>])", r"\\\1", label)
                lines.append(f"- [{label}]({target})" + ("" if shared else note))
                if not note.strip():
                    lines.extend("  - " + item for item in evidence[path])
            if shared:
                lines.append("")
    if obsidian_sources:
        lines = add_source_links("\n".join(lines) + "\n", name).splitlines()
    write_catalog(catalog, previous, files, lines)
    return [os.fsdecode(path) for path in missing]


def refresh(store, name, *, obsidian_sources=False):
    root = store.parent
    ignore = checked(store / ".gitignore")
    existing = ignore.read_bytes() if ignore.exists() else b""
    if b"/.article-writer.lock" not in existing.splitlines():
        atomic_write(ignore, existing.rstrip(b"\n") + (b"\n" if existing else b"") + b"/.article-writer.lock\n")
    files = paths(root, store)
    missing = refresh_catalog(root, checked(store / "FILES.md"), name, files, obsidian_sources)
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
    write_dated_navigation(overview, body)
    return missing
