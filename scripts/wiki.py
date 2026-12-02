#!/usr/bin/env python3
"""Maintain a project-scoped Markdown vault and its derived navigation."""

import argparse
import hashlib
import html
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import quote
import project_inventory
import wiki_storage as storage
from wiki_storage import atomic_write, slug


CATEGORIES = {
    "explain": "解説", "procedure": "手順", "decision": "判断",
    "reference": "参照", "tool": "ツール", "troubleshooting": "トラブルシュート",
}
LEGACY = {"concepts": "explain", "topics": "explain", "references": "reference"}
NATIVE = {"concept": "explain", "person": "explain", "tool": "tool", "method": "procedure",
          "topic": "explain", "comparison": "decision"}
USAGE_FIELDS = ("purpose", "when", "example", "environment")
BODY_START = "<!-- wiki:body -->"
BODY_END = "<!-- wiki:end -->"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def one_line(value, name):
    if not isinstance(value, str) or not value.strip() or len(value.splitlines()) != 1:
        raise ValueError(f"{name} must be a nonempty single line")
    return value.strip()


def safe_path(root, *parts):
    path = root.joinpath(*parts)
    if not path.is_relative_to(root):
        raise ValueError(f"path outside vault: {path}")
    checked = storage.checked(path)
    if checked != path:
        raise ValueError(f"unexpected relative path components: {path}")
    return checked


def article_path(topic, ident):
    parts = ident.split("/")
    native = len(parts) == 2 and parts[0] in NATIVE
    managed = len(parts) == 3 and parts[0] == "wiki" and parts[1] in CATEGORIES | LEGACY
    if not (native or managed):
        raise ValueError("expected a wiki page ID (without .md); see list")
    name = parts[-1]
    if not native:
        slug(name)
    elif not name or name.startswith(".") or any(ord(c) < 32 for c in name):
        raise ValueError("invalid native article name")
    if name.casefold() == "_index" or name.endswith(".md"):
        raise ValueError("reserved article name or unexpected .md extension")
    return safe_path(topic, *parts[:-1], name + ".md")


def json_text(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def link(label, target):
    label = str(label).replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")
    url = target.as_posix() if isinstance(target, Path) else str(target)
    return f"[{label}]({quote(url, safe='/._-')})"


def table_text(value):
    return html.escape(value, quote=False).replace("|", "&#124;")


def usage_table(rows):
    lines = ["| 用途 | ツール | 選ぶ条件 | 実行例 | 確認環境 |", "| --- | --- | --- | --- | --- |"]
    for title, url, use in sorted(rows, key=lambda row: (row[2]["purpose"], row[0])):
        tool = link(table_text(title), url) if url else table_text(title)
        cells = [table_text(use["purpose"]), tool, table_text(use["when"]),
                 "<code>" + table_text(use["example"]) + "</code>", table_text(use["environment"])]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def normalize(data, existing_tags):
    category = one_line(data["category"], "category")
    if category not in CATEGORIES:
        raise ValueError("unsupported category: " + category)
    title = one_line(data["title"], "title")
    body = data["body"]
    if not isinstance(body, str) or not body.strip() or BODY_START in body or BODY_END in body:
        raise ValueError("body must be nonempty Markdown without reserved markers")
    tags = data.get("tags", [])
    if not isinstance(tags, list) or (len(tags) > 3 and tags != existing_tags):
        raise ValueError("tags must be a list of at most 3 strings")
    # Existing articles often include their title as a heading; the writer adds that heading.
    lines = body.strip().splitlines()
    if lines[0].strip() == "# " + title and any(line.strip() for line in lines[1:]):
        body = "\n".join(lines[1:])
    evidence = data["evidence"]
    if not isinstance(evidence, list) or not evidence:
        raise ValueError("supply at least one {source, observation} evidence note")
    notes = []
    for item in evidence:
        source = one_line(item["source"], "evidence.source")
        observation = item["observation"]
        if not isinstance(observation, str) or not observation.strip():
            raise ValueError("evidence.observation must contain a verified observation")
        note = {"source": source, "observation": observation.strip()}
        if note not in notes:
            notes.append(note)
    uses = []
    status = data.get("status", "active")
    if status not in ("active", "pending") or (status == "pending" and category != "tool"):
        raise ValueError("status must be active or, for unresolved tools, pending")
    if category == "tool":
        if not isinstance(data.get("uses"), list):
            raise ValueError("tool uses must be a list")
        if status == "active" and not data["uses"]:
            raise ValueError("active tool articles need at least one use")
        if status == "pending" and data["uses"]:
            raise ValueError("pending tool articles cannot publish recommendations")
        for use in data["uses"]:
            row = {key: one_line(use[key], key) for key in USAGE_FIELDS[:3]}
            row["environment"] = one_line(use.get("environment", "未確認"), "environment")
            uses.append(row)
    return {"category": category, "title": title,
            "question": one_line(data["question"], "question"),
            "tags": list(dict.fromkeys(one_line(tag, "tag") for tag in tags)),
            "uses": uses, "status": status, "evidence": notes, "body": body.strip()}


def split_document(text):
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        raise ValueError("article has no Markdown frontmatter")
    for i, line in enumerate(lines[1:], 1):
        if line.strip() == "---":
            return "".join(lines[1:i]), "".join(lines[i + 1:])
    raise ValueError("unclosed Markdown frontmatter")


def fields(header):
    """Keep original YAML intact; interpret our JSON values and the legacy scalar/list subset."""
    result = {}
    last = None
    for line in header.splitlines():
        match = re.match(r"^([\w-]+):\s*(.*)$", line)
        if match:
            last, value = match.groups()
            try:
                result[last] = json.loads(value)
            except ValueError:
                if not value:
                    result[last] = []
                elif value.startswith("[") and value.endswith("]"):
                    result[last] = [v.strip().strip("'\"") for v in value[1:-1].split(",") if v.strip()]
                else:
                    result[last] = value.strip("'\"")
        elif line.lstrip().startswith("- ") and isinstance(result.get(last), list):
            result[last].append(line.lstrip()[2:].strip().strip("'\""))
    return result


def evidence_file(note):
    data = (f"# 根拠記録\n\n出典: {note['source']}\n\n{note['observation']}\n").encode()
    return f"raw/evidence/{digest(data)}.md", data


def read_article(topic, path):
    raw = path.read_bytes()
    header, content = split_document(raw.decode("utf-8-sig"))
    meta = fields(header)
    category = meta.get("category", path.parent.name)
    category = {**NATIVE, **LEGACY}.get(category, category)
    if category not in CATEGORIES:
        raise ValueError(f"unknown category {category!r} in {path}")
    doc = {"id": path.relative_to(topic).with_suffix("").as_posix(), "hash": digest(raw),
           "title": meta.get("title", path.stem), "category": category,
           "question": meta.get("wiki_question", meta.get("summary", path.stem)),
           "tags": meta.get("tags", []), "aliases": meta.get("aliases", []), "uses": meta.get("wiki_uses", []),
           "status": meta.get("wiki_status", "pending" if category == "tool" and not meta.get("wiki_uses") else "active"),
           "history": meta.get("wiki_history", []),
           "evidence": meta.get("wiki_evidence", []), "body": content.strip()}
    if BODY_START in content and BODY_END in content:
        doc["body"] = content.split(BODY_START, 1)[1].split(BODY_END, 1)[0].strip()
    elif BODY_START in content:
        doc["body"] = content.split(BODY_START, 1)[1].strip()
    if meta.get("sources"):
        doc["legacy_sources"] = meta["sources"]
    return doc, header


def build_article(doc, old_header, path, topic):
    values = {"title": doc["title"], "category": doc["category"], "tags": doc["tags"],
              "wiki_question": doc["question"], "wiki_uses": doc["uses"],
              "wiki_evidence": doc["evidence"], "wiki_status": doc["status"],
              "wiki_history": doc["history"]}
    chunks = re.split(r"(?m)(?=^[\w-]+:)", old_header)
    # Preserve all unrelated fields including legacy aliases, sources and dates.
    retained = "".join(chunk for chunk in chunks if chunk.partition(":")[0] not in values)
    header = retained.rstrip() + "\n" if retained.strip() else ""
    header += "".join(f"{name}: {json_text(value)}\n" for name, value in values.items())
    sections = [f"---\n{header}---", f"# {doc['title']}", doc["question"]]
    if doc["status"] == "pending":
        sections.append("**確認保留** — 用途と実行例の再確認待ち。")
    if doc["uses"]:
        sections.append(usage_table((doc["title"], None, use) for use in doc["uses"]))
    native = path.parent.parent == topic
    if not native:
        sections.extend([BODY_START, doc["body"], BODY_END])
    sections.append("## 根拠")
    links = []
    for note in doc["evidence"]:
        name, _ = evidence_file(note)
        links.append("- " + link(note["source"], os.path.relpath(topic / name, path.parent)))
    sections.append("\n".join(links))
    if doc["history"]:
        sections.extend(["## 訂正前の記録",
                         "\n".join("- " + link(rev[:12], os.path.relpath(topic / "raw/article-history" / (rev + ".md"), path.parent))
                                   for rev in doc["history"])])
    if native:
        # Studio appends to the trailing history section. Keep all appended text in the body.
        sections.extend([BODY_START, doc["body"]])
    return ("\n\n".join(sections) + "\n").encode()


def articles(topic):
    wiki = safe_path(topic, "wiki")
    dirs = [safe_path(wiki, family) for family in (*CATEGORIES, *LEGACY)]
    dirs.extend(safe_path(topic, family) for family in NATIVE)
    for directory in dirs:
        for path in sorted(directory.glob("*.md")):
            if path.name.casefold() != "_index.md":
                yield read_article(topic, safe_path(directory, path.name))[0]


def write_navigation(path, markdown, *, title, wiki_name):
    properties = {"title": title, "type": path.stem.lower(), "wiki": wiki_name}
    lines = ["---"]
    for key, value in properties.items():
        lines.append(f"{key}: {json.dumps(value, ensure_ascii=False)}")
    lines.extend(["---", "", markdown.rstrip("\n"), ""])
    atomic_write(path, "\n".join(lines).encode("utf-8"))


def indexes(topic, name=None, project=False, review=None, *, obsidian_sources=False):
    docs = sorted(articles(topic), key=lambda d: (d["title"], d["id"]))
    name = name or topic.name
    lines = [f"# {name}", link("ツール用途別早見表", "TOOLS.md")]
    if project:
        missing = project_inventory.refresh(topic, name, obsidian_sources=obsidian_sources)
        if review is not None:
            review.extend(missing)
        lines[1:1] = [link("プロジェクト概要", "OVERVIEW.md"), link("ファイル一覧", "FILES.md")]
    rows = []
    for category, label in CATEGORIES.items():
        grouped = [d for d in docs if d["category"] == category]
        if grouped:
            lines.append(f"## {label}")
            entries = []
            for doc in grouped:
                target = doc["id"] + ".md"
                state = "（確認保留）" if doc["status"] == "pending" else ""
                entries.append("- " + link(doc["title"], target) + state + " — " + doc["question"])
                if doc["status"] == "active":
                    rows.extend((doc["title"], target, use) for use in doc["uses"])
            lines.append("\n".join(entries))
    sheet = "# ツール用途別早見表\n\n" + usage_table(rows) + "\n"
    write_navigation(safe_path(topic, "TOOLS.md"), sheet, title="ツール用途別早見表", wiki_name=name)
    write_navigation(safe_path(topic, "INDEX.md"), "\n\n".join(lines), title=name, wiki_name=name)
    return docs


def vault_topics(vault):
    projects = storage.read_registry(vault)
    shared = storage.shared_topics(vault)
    return [(name, storage.registered_store(record)) for name, record in sorted(projects.items())] + [
        (name, path) for name, path in sorted(shared.items()) if name not in projects]


def vault_index(vault):
    projects = storage.read_registry(vault)
    shared = storage.shared_topics(vault)
    lines = ["# プロジェクト Wiki", "", "## プロジェクト", ""]
    for name, record in sorted(projects.items()):
        target = storage.registered_store(record) / "INDEX.md"
        available = target.resolve() == target and target.is_file()
        hint = "" if available else "（保管庫未接続）"
        if storage.WINDOWS and available:
            storage.ensure_project_link(vault, name, target.parent)
        alias = vault / name
        relative_target = Path(name) / "INDEX.md"
        linked = storage.has_project_link(alias, target.parent)
        entry = "- " + (link(name, relative_target) if linked else f"[{name}]({target.as_uri()})")
        lines.append(entry + hint)
    lines.extend(["", "## 共通知識", ""])
    for name, path in sorted(shared.items()):
        if name not in projects:
            lines.append("- " + link(name, path.relative_to(vault) / "INDEX.md"))
    write_navigation(safe_path(vault, "INDEX.md"), "\n".join(lines), title="プロジェクト Wiki", wiki_name="hub")
    # Preserve additional upstream registrations and metadata; keep real project routes in sync.
    path = safe_path(vault, "wikis.json")
    data = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {"default": "<HUB>", "wikis": {"hub": {"path": "<HUB>"}}, "local_wikis": []}
    table = data.setdefault("wikis", {})
    for name, record in projects.items():
        table.setdefault(name, {})["path"] = str(storage.registered_store(record))
    for name in shared.keys() - projects.keys():
        table.setdefault(name, {})["path"] = "topics/" + name
    atomic_write(path, (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())


def put(topic, args):
    path = article_path(topic, args.id)
    header = ""
    previous = {}
    if path.exists():
        previous, header = read_article(topic, path)
    expected = previous.get("hash")
    data = sys.stdin.buffer.read() if args.input == "-" else Path(args.input).read_bytes()
    doc = normalize(json.loads(data.decode("utf-8-sig")), previous.get("tags"))
    if not previous and path.parent.name != doc["category"]:
        raise ValueError("new article ID must match its category")
    doc["history"] = list(previous.get("history", []))
    withdrew_use = previous.get("category") == "tool" and any(
        use not in doc["uses"] for use in previous["uses"])
    if withdrew_use and expected not in doc["history"]:
        doc["history"].append(expected)
    result = build_article(doc, header, path, topic)
    new_hash = digest(result)
    if new_hash != expected and args.expect != expected:
        raise ValueError("article version conflict: get the current article and merge before retrying")
    if withdrew_use:
        history_path = safe_path(topic, "raw", "article-history", expected + ".md")
        old_bytes = path.read_bytes()
        if digest(old_bytes) != expected:
            raise ValueError("article changed during write; reread before correcting")
        if history_path.exists() and history_path.read_bytes() != old_bytes:
            raise ValueError("historical article checksum mismatch")
        atomic_write(history_path, old_bytes)
    for note in doc["evidence"]:
        name, snapshot = evidence_file(note)
        dest = safe_path(topic, name)
        if dest.exists() and dest.read_bytes() != snapshot:
            raise ValueError(f"source evidence changed: {name}")
        atomic_write(dest, snapshot)
    atomic_write(path, result)
    return {"id": args.id, "hash": new_hash}


def cli():
    if storage.WINDOWS:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vault", type=Path, default=storage.default_hub())
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("init", "index", "list", "get", "put"):
        command = sub.add_parser(name)
        command.add_argument("topic", nargs=None if name == "init" else "?")
        if name == "init":
            dest = command.add_mutually_exclusive_group()
            dest.add_argument("--project-root", type=Path)
            dest.add_argument("--shared", action="store_true")
        if name in ("get", "put"):
            command.add_argument("id")
        if name == "put":
            command.add_argument("--input", required=True)
            command.add_argument("--expect")
    args = parser.parse_args()
    os.umask(0o077)
    vault = storage.checked(args.vault.expanduser())
    obsidian_sources = (vault / ".obsidian-source-links").is_file()
    vault.mkdir(mode=0o700, exist_ok=True, parents=True)
    if args.cmd == "init":
        with storage.lock_file(vault / ".registry.lock"):
            topic = storage.bind_topic(vault, args.topic, args.project_root, args.shared)
            storage.init_obsidian(vault)
            with storage.locked_topic(topic):
                if not args.shared:
                    storage.init_obsidian(topic)
                review = []
                indexes(topic, args.topic, not args.shared, review, obsidian_sources=obsidian_sources)
            if not args.shared and not storage.WINDOWS:
                storage.ensure_project_link(vault, args.topic, topic)
            vault_index(vault)
        result = {"topic": args.topic, "wiki": str(topic)}
        if not args.shared:
            result["files_to_describe"] = review
    elif args.cmd == "index" and not args.topic:
        skipped = []
        with storage.lock_file(vault / ".registry.lock"):
            for name, target in vault_topics(vault):
                if target.resolve() == target and target.is_dir():
                    with storage.locked_topic(target):
                        indexes(target, name, name in storage.read_registry(vault),
                                obsidian_sources=obsidian_sources)
                else:
                    skipped.append(name)
            vault_index(vault)
        result = {"vault": str(vault), "unavailable": skipped}
    else:
        name, topic = storage.resolve_topic(vault, args.topic)
        with storage.locked_topic(topic):
            project = name in storage.read_registry(vault)
            if project and args.cmd in ("list", "get"):
                project_inventory.refresh(topic, name, obsidian_sources=obsidian_sources)
            if args.cmd == "get":
                result, _ = read_article(topic, article_path(topic, args.id))
            elif args.cmd == "list":
                result = [{k: d[k] for k in ("id", "category", "title", "question", "tags", "status", "hash")}
                          for d in articles(topic)]
            else:
                result = put(topic, args) if args.cmd == "put" else {"topic": name, "wiki": str(topic)}
                indexes(topic, name, project, obsidian_sources=obsidian_sources)
        # Registration alone changes global navigation. Ordinary puts only write local files.
        if args.cmd == "index":
            with storage.lock_file(vault / ".registry.lock"):
                vault_index(vault)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        cli()
    except (ValueError, TypeError, KeyError, OSError) as error:
        print(f"wiki: {error}", file=sys.stderr)
        sys.exit(1)
