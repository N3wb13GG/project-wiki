#!/usr/bin/env python3
"""Maintain a project-scoped Markdown vault and its derived navigation."""

import argparse
import hashlib
import html
import json
import os
import re
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit
from urllib.request import url2pathname

import project_inventory
import wiki_archive
import wiki_insights as insights
import wiki_retract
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


def tool_metadata(category, data):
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
            if not isinstance(use, dict) or not all(key in use for key in USAGE_FIELDS[:3]):
                raise ValueError("tool uses require purpose, when and example")
            row = {key: one_line(use[key], key) for key in USAGE_FIELDS[:3]}
            row["environment"] = one_line(use.get("environment", "未確認"), "environment")
            uses.append(row)
    return status, uses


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
    status, uses = tool_metadata(category, data)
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
           "created": meta.get("created"), "updated": meta.get("updated"),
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
    values.update(created=doc["created"], updated=doc["updated"])
    # Preserve unrelated fields including legacy aliases and sources.
    retained = "".join(chunk for chunk in chunks if chunk.partition(":")[0] not in values)
    header = retained.rstrip() + "\n" if retained.strip() else ""
    header += "".join(f"{name}: {json_text(value)}\n" for name, value in values.items()
                      if name not in ("created", "updated"))
    header += f"created: {doc['created']}\nupdated: {doc['updated']}\n"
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


def article_paths(topic):
    wiki = safe_path(topic, "wiki")
    dirs = [safe_path(wiki, family) for family in (*CATEGORIES, *LEGACY)]
    dirs.extend(safe_path(topic, family) for family in NATIVE)
    for directory in dirs:
        for path in sorted(directory.glob("*.md")):
            if path.name.casefold() != "_index.md":
                yield safe_path(directory, path.name)


def articles(topic):
    for path in article_paths(topic):
        yield read_article(topic, path)[0]


def lint_dates(meta):
    dates = {}
    for name in ("created", "updated"):
        value = meta.get(name)
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError(f"{name} must be a date in YYYY-MM-DD format")
        try:
            dates[name] = date.fromisoformat(value)
        except ValueError as error:
            raise ValueError(f"{name} is not a valid calendar date: {value}") from error
    if dates["updated"] < dates["created"]:
        raise ValueError("updated must be on or after created")


def lint_article(text, path, topic):
    header, body = split_document(text)
    keys = re.findall(r"(?m)^([\w-]+):", header)
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate frontmatter field")
    meta = fields(header)
    lint_dates(meta)
    category = meta.get("category")
    if not isinstance(category, str) or {**NATIVE, **LEGACY}.get(category, category) not in CATEGORIES:
        raise ValueError("invalid article category")
    one_line(meta.get("title"), "title")
    if not body.strip():
        raise ValueError("article body is empty")
    if "wiki_question" in meta or path.parent.parent == topic / "wiki" and path.parent.name in CATEGORIES:
        one_line(meta.get("wiki_question"), "wiki_question")
        if not isinstance(meta.get("tags"), list):
            raise ValueError("tags must be a list")
        for tag in meta["tags"]:
            one_line(tag, "tag")
        if category == "tool" or "wiki_status" in meta:
            tool_metadata(category, {"status": meta.get("wiki_status", "active"),
                                     "uses": meta.get("wiki_uses", [])})
        evidence = meta.get("wiki_evidence")
        if not isinstance(evidence, list) or not evidence:
            raise ValueError("wiki_evidence must contain a source and observation")
        for note in evidence:
            if not isinstance(note, dict):
                raise ValueError("invalid evidence entry")
            one_line(note.get("source"), "evidence.source")
            if not isinstance(note.get("observation"), str) or not note["observation"].strip():
                raise ValueError("evidence.observation must contain a verified observation")
    return meta


def lint_topic(topic, *, candidates=None):
    paths = list(article_paths(topic))
    findings = []
    for path in paths:
        try:
            meta = lint_article(path.read_text(encoding="utf-8-sig"), path, topic)
        except (ValueError, OSError) as error:
            findings.append({"path": path.relative_to(topic).as_posix(), "error": str(error)})
        else:
            if candidates is not None:
                candidates.append({
                    "id": path.relative_to(topic).with_suffix("").as_posix(),
                    "title": meta["title"],
                    "question": meta.get("wiki_question", meta.get("summary", path.stem)),
                    "created": meta["created"], "updated": meta["updated"],
                })
    return {"checked": len(paths), "findings": findings}


def write_navigation(path, markdown, *, title, wiki_name):
    properties = {"title": title, "type": path.stem.lower(), "wiki": wiki_name}
    lines = ["---"]
    for key, value in properties.items():
        lines.append(f"{key}: {json.dumps(value, ensure_ascii=False)}")
    lines.extend(["---", "", markdown.rstrip("\n"), ""])
    project_inventory.write_dated_navigation(path, "\n".join(lines))


def indexes(topic, name=None, project=False, review=None, *, obsidian_sources=False):
    docs = sorted(articles(topic), key=lambda d: (d["title"], d["id"]))
    name = name or topic.name
    lines = [f"# {name}", link("ツール用途別早見表", "TOOLS.md")]
    if project:
        missing = project_inventory.refresh(topic, name, obsidian_sources=obsidian_sources)
        if review is not None:
            review.extend(missing)
        lines[1:1] = [link("プロジェクト概要", "OVERVIEW.md"), link("ファイル一覧", "FILES.md")]
        if safe_path(topic, "SCHEMA.MD").is_file():
            lines.insert(3, link("プロジェクト固有のルール", "SCHEMA.MD"))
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


def archived_topics(vault):
    return wiki_archive.load(vault)["archived"]


def vault_topics(vault):
    projects = storage.read_registry(vault)
    shared = storage.shared_topics(vault)
    archived = archived_topics(vault)
    return [(name, storage.registered_store(record)) for name, record in sorted(projects.items()) if name not in archived] + [
        (name, path) for name, path in sorted(shared.items()) if name not in projects and name not in archived]


def index_links(markdown):
    # Use the same bundled Markdown parser as the HTML exporter.
    wheel = str(Path(__file__).resolve().parents[1] / "assets/html/mistune-3.4.0-py3-none-any.whl")
    if wheel not in sys.path:
        sys.path.insert(0, wheel)
    import mistune
    def links(tokens):
        for token in tokens:
            if token["type"] == "link":
                yield token["attrs"]["url"]
            yield from links(token.get("children", ()))
    yield from links(mistune.create_markdown(renderer="ast")(markdown))


def lint_navigation(root, names):
    findings = []
    for name in names:
        path = root / name
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (ValueError, OSError) as error:
            findings.append({"path": name, "error": str(error)})
            continue
        try:
            header, _ = split_document(text)
            for field in ("created", "updated"):
                if len(re.findall(rf"(?m)^{field}:", header)) > 1:
                    raise ValueError(f"duplicate {field} property")
            lint_dates(fields(header))
        except (ValueError, OSError) as error:
            findings.append({"path": name, "error": str(error)})
        if name != "INDEX.md":
            continue
        try:
            for target in index_links(text):
                url = urlsplit(target)
                if url.scheme == "file":
                    local = Path(url2pathname(("//" + url.netloc if url.netloc else "") + url.path))
                elif not url.scheme and not url.netloc and url.path:
                    local = root / unquote(url.path)
                else:
                    continue
                if not local.exists():
                    findings.append({"path": name, "error": f"broken link: {target}"})
        except (ValueError, OSError) as error:
            findings.append({"path": name, "error": str(error)})
    return findings


def lint_wikis(targets, limit, *, projects, hub=None):
    candidates, findings, unavailable = [], [], []
    checked = 0
    navigation_checked = 0
    if hub is not None:
        findings.extend({"topic": "hub", **f} for f in lint_navigation(hub, ["INDEX.md"]))
        navigation_checked += 1
    for name, target in targets:
        if target.resolve() != target or not target.is_dir():
            unavailable.append(name)
            continue
        names = ["INDEX.md", "TOOLS.md"]
        if name in projects:
            names.extend(["OVERVIEW.md", "FILES.md"])
        if (target / "SCHEMA.MD").exists():
            names.append("SCHEMA.MD")
        findings.extend({"topic": name, **f} for f in lint_navigation(target, names))
        navigation_checked += len(names)
        articles_to_review = []
        report = lint_topic(target, candidates=articles_to_review)
        checked += report["checked"]
        findings.extend({"topic": name, **finding} for finding in report["findings"])
        candidates.extend({"topic": name, **article} for article in articles_to_review)
    candidates.sort(key=lambda article: (article["updated"], article["created"],
                                         article["topic"], article["id"]))
    return {"checked": checked, "navigation_checked": navigation_checked, "lint_findings": findings, "unavailable": unavailable,
            "candidates": candidates[:limit]}


def vault_index(vault):
    projects = storage.read_registry(vault)
    shared = storage.shared_topics(vault)
    lines = ["# プロジェクト Wiki", "", "## プロジェクト", ""]
    archived = archived_topics(vault)
    for name, record in sorted(projects.items()):
        if name in archived:
            continue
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
        if name not in projects and name not in archived:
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


def put(topic, args, supplied=None):
    path = article_path(topic, args.id)
    header = ""
    previous = {}
    if path.exists():
        previous, header = read_article(topic, path)
    expected = previous.get("hash")
    doc = normalize(supplied if supplied is not None else insights.payload(args), previous.get("tags"))
    if not previous and path.parent.name != doc["category"]:
        raise ValueError("new article ID must match its category")
    doc["history"] = list(previous.get("history", []))
    withdrew_use = previous.get("category") == "tool" and any(
        use not in doc["uses"] for use in previous["uses"])
    if withdrew_use:
        old_bytes = path.read_bytes()
        if digest(old_bytes) != expected:
            raise ValueError("article changed during write; reread before correcting")
        snapshot = wiki_retract.CREDENTIAL.sub(wiki_retract.MASK, old_bytes.decode("utf-8")).encode()
        snapshot_hash = digest(snapshot)
        if snapshot_hash not in doc["history"]:
            doc["history"].append(snapshot_hash)
    header = wiki_retract.CREDENTIAL.sub(wiki_retract.MASK, header)
    today = date.today().isoformat()
    prior_date = min(today, datetime.fromtimestamp(path.stat().st_mtime).date().isoformat()) if previous else today
    doc["created"] = previous.get("created") or prior_date
    doc["updated"] = previous.get("updated") or today
    result = build_article(doc, header, path, topic)
    if digest(result) != expected:
        doc["updated"] = max(today, doc["updated"], doc["created"])
        result = build_article(doc, header, path, topic)
    new_hash = digest(result)
    if args.expect != expected and (args.expect is not None or new_hash != expected):
        raise ValueError("article version conflict: get the current article and merge before retrying")
    lint_article(result.decode("utf-8"), path, topic)
    if new_hash == expected:
        return {"id": args.id, "hash": new_hash, "lint": "passed"}
    if withdrew_use:
        history_path = safe_path(topic, "raw", "article-history", snapshot_hash + ".md")
        if history_path.exists() and history_path.read_bytes() != snapshot:
            raise ValueError("historical article checksum mismatch")
        atomic_write(history_path, snapshot)
    for note in doc["evidence"]:
        name, snapshot = evidence_file(note)
        dest = safe_path(topic, name)
        if dest.exists() and dest.read_bytes() != snapshot:
            raise ValueError(f"source evidence changed: {name}")
        atomic_write(dest, snapshot)
    atomic_write(path, result)
    return {"id": args.id, "hash": new_hash, "lint": "passed"}


def matching_tools(topic, query, limit, *, with_article=False, freshness=None):
    phrase = query.strip().casefold()
    words = set(phrase.split())
    full_matches = []
    partial_matches = []
    for doc in articles(topic):
        if doc["category"] != "tool" or doc["status"] != "active":
            continue
        title = doc["title"].casefold()
        for use in doc["uses"]:
            purpose = use["purpose"].casefold()
            searchable = " ".join([title, *doc["tags"], *use.values()]).casefold()
            hits = sum(word in title or word in purpose for word in words)
            row = {"id": doc["id"], "title": doc["title"], **use}
            if all(word in searchable for word in words):
                priority = (phrase not in (purpose, title), -hits)
                full_matches.append((priority, row, doc))
            elif hits:
                partial_matches.append((-hits, row, doc))
    matches = full_matches or partial_matches
    matches.sort(key=lambda item: (item[0], item[1]["id"], item[1]["purpose"]))
    result = {"matches": [row for _, row, _ in matches[:limit]], "total": len(matches)}
    if freshness:
        for _, row, doc in matches[:limit]:
            if "freshness" not in doc:
                doc["freshness"] = freshness(doc)
            row["freshness"] = doc["freshness"]
    if with_article and len(matches) == 1:
        result["article"] = matches[0][2]
    return result


def cli():
    if storage.WINDOWS:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vault", type=Path, default=storage.default_hub())
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("init", "index", "list", "get", "put", "lint", "schema"):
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
        if name == "schema":
            command.add_argument("--input", help="UTF-8 Markdown body, or - for stdin")
        if name == "list":
            command.add_argument("--oldest-first", action="store_true")
        if name == "lint":
            command.add_argument("--limit", type=int, default=10)
    for verb in ("find", "refs", "trace"):
        search = sub.add_parser(verb)
        if verb == "refs":
            search.add_argument("direction", choices=("to", "from"))
        search.add_argument("subject", metavar={"find": "PATTERN", "refs": "PATH", "trace": "START"}[verb])
        if verb == "trace":
            search.add_argument("end", metavar="END")
        search.add_argument("scope_marker", nargs="?", choices=("in",))
        search.add_argument("scope", nargs="?", metavar="PATH")
        search.add_argument("-n", action="store_true", help="include line numbers")
        search.add_argument("--limit", type=int, default=3)
        if verb == "find":
            search.add_argument("-r", action="store_true", help="search recursively")
            search.add_argument("-i", action="store_true", help="ignore case")
    ensure = sub.add_parser("ensure", help="reuse or initialize the development project Wiki")
    ensure.add_argument("--project-root", type=Path, help="explicit development root for a non-Git project")
    where = sub.add_parser("where", help="show the resolved wiki registration and paths")
    where.add_argument("topic", nargs="?")
    tools = sub.add_parser("tools", help="look up verified tool uses by purpose")
    tools.add_argument("query")
    tools.add_argument("--topic")
    tools.add_argument("--with-article", action="store_true", help="include the article for a single matching use")
    tools.add_argument("--limit", type=int, default=5)
    export = sub.add_parser("export-html", help="export wiki articles to a single HTML file")
    export.add_argument("topic", nargs="?", help="registered topic; defaults to the working project")
    export.add_argument("article", nargs="*", help="article IDs; defaults to all articles")
    export.add_argument("--output", type=Path, help="destination .html file")
    archive = sub.add_parser("archive")
    actions = archive.add_subparsers(dest="action", required=True)
    actions.add_parser("list")
    auto = actions.add_parser("auto")
    auto.add_argument("--apply", action="store_true")
    for action in ("topic", "restore", "complete", "reopen"):
        actions.add_parser(action).add_argument("topic")
    retract = sub.add_parser("retract")
    retract.add_argument("topic", nargs="?")
    retract.add_argument("--apply", action="store_true")
    existing_commands = set(sub.choices)
    insights.register(sub)
    args = parser.parse_args()
    os.umask(0o077)
    vault = storage.checked(args.vault.expanduser())
    if args.cmd not in existing_commands:
        result = insights.run(sys.modules[__name__], vault, args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.cmd in ("find", "refs", "trace"):
        import wiki_search
        if args.limit < 1 or not args.subject or bool(args.scope_marker) != bool(args.scope):
            parser.error("supply nonempty operands, a positive limit, and a path after 'in'")
        terms = [args.subject]
        if args.cmd == "refs":
            terms.insert(0, args.direction)
        elif args.cmd == "trace":
            terms.append(args.end)
        return wiki_search.execute(args, args.cmd, terms, args.scope or ".", vault)
    if args.cmd in ("tools", "where"):
        name, topic = storage.resolve_topic(vault, args.topic)
        record = storage.read_registry(vault).get(name)
        result = {"topic": name, "project_root": record["root"] if record else None,
                  "wiki": str(topic), "cwd": str(Path.cwd()), "archived": name in archived_topics(vault)}
        if args.cmd == "tools":
            if not args.query.strip() or args.limit < 1:
                parser.error("tools needs a nonempty query and a positive limit")
            root = insights.checkout(vault, name)
            result.update(matching_tools(
                topic, args.query, args.limit, with_article=args.with_article,
                freshness=lambda doc: insights.freshness(vault, name, topic, doc, root)))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "export-html":
        import export_html
        print(export_html.export(vault, args.topic, args.article, args.output))
        return 0
    if args.cmd == "archive":
        if args.action == "list":
            state = wiki_archive.load(vault)
            print(json_text({"archived": sorted(state["archived"]), "completed": sorted(state["completed"])}))
            return 0
        vault.mkdir(mode=0o700, exist_ok=True, parents=True)
        with storage.lock_file(vault / ".registry.lock"):
            state = wiki_archive.load(vault)
            archived = state["archived"]
            completed = state["completed"]
            projects = storage.read_registry(vault)
            report = {}
            if args.action == "auto":
                eligible, skipped = [], []
                for name, record in sorted(projects.items()):
                    if name in archived:
                        continue
                    if name in completed:
                        eligible.append(name)
                        continue
                    try:
                        topic = storage.registered_store(record)
                        if not topic.is_dir():
                            skipped.append(name)
                            continue
                        with storage.locked_topic(topic):
                            if wiki_archive.inactive(topic, state["restored"].get(name)):
                                eligible.append(name)
                    except (ValueError, OSError, subprocess.SubprocessError):
                        skipped.append(name)
                report.update(eligible=eligible, skipped=skipped, applied=args.apply)
                if args.apply:
                    archived.update(eligible)
            else:
                if args.topic not in projects and args.topic not in storage.shared_topics(vault):
                    raise ValueError("unknown registered topic")
                if args.action == "topic":
                    archived.add(args.topic)
                elif args.action == "complete":
                    if args.topic not in projects:
                        raise ValueError("completion tracking requires a registered project")
                    completed.add(args.topic)
                else:
                    completed.discard(args.topic)
                    if args.action == "restore":
                        archived.discard(args.topic)
                        state["restored"][args.topic] = date.today().isoformat()
            if args.action != "auto" or args.apply:
                wiki_archive.save(vault, state)
                vault_index(vault)
            report.update(archived=sorted(archived), completed=sorted(completed))
        print(json_text(report))
        return 0
    if args.cmd == "retract":
        _, topic = storage.resolve_topic(vault, args.topic)
        with storage.locked_topic(topic):
            report = wiki_retract.retract(topic, args.apply, article_paths, lint_article)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "schema":
        name, topic = storage.resolve_topic(vault, args.topic)
        guide = safe_path(topic, "SCHEMA.MD")
        if args.input:
            data = sys.stdin.buffer.read() if args.input == "-" else Path(args.input).read_bytes()
            body = wiki_retract.redact_input(data.decode("utf-8-sig").replace("\r\n", "\n"))
            if not body.strip() or body.startswith("---\n"):
                raise ValueError("supply a nonempty Markdown body without frontmatter")
            with storage.locked_topic(topic):
                header = ""
                if guide.exists():
                    prior = guide.read_text(encoding="utf-8-sig")
                    if prior.startswith("---\n"):
                        header, _ = split_document(prior)
                text = "---\n" + header + "---\n" + body.rstrip() + "\n"
                project_inventory.write_dated_navigation(guide, text)
                indexes(topic, name, name in storage.read_registry(vault),
                        obsidian_sources=(vault / ".obsidian-source-links").is_file())
        print(guide.read_text(encoding="utf-8-sig").rstrip() if guide.is_file()
              else f"{name} にプロジェクト固有のルールは登録されていません。")
        return 0
    if args.cmd == "lint":
        if args.limit < 1:
            parser.error("--limit must be at least 1")
        targets = [storage.resolve_topic(vault, args.topic)] if args.topic else vault_topics(vault)
        result = lint_wikis(targets, args.limit, projects=storage.read_registry(vault),
                            hub=None if args.topic else vault)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return bool(result["lint_findings"] or result["unavailable"])
    if args.cmd in ("list", "get"):
        name, topic = storage.resolve_topic(vault, args.topic)
        if args.cmd == "get":
            result, _ = read_article(topic, article_path(topic, args.id))
            result["freshness"] = insights.freshness(vault, name, topic, result, insights.checkout(vault, name))
        else:
            docs = list(articles(topic))
            if args.oldest_first:
                docs.sort(key=lambda d: (d["updated"] or d["created"] or "", d["id"]))
            result = [{k: d[k] for k in ("id", "category", "title", "question", "tags", "status",
                                       "hash", "created", "updated")} for d in docs]
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    obsidian_sources = (vault / ".obsidian-source-links").is_file()
    vault.mkdir(mode=0o700, exist_ok=True, parents=True)
    if args.cmd in ("init", "ensure"):
        with storage.lock_file(vault / ".registry.lock"):
            if args.cmd == "ensure":
                cwd = (args.project_root or Path.cwd()).resolve()
                if not cwd.is_dir() or cwd.is_relative_to(vault):
                    parser.error("choose an existing development directory outside the Wiki hub")
                try:
                    name, topic = storage.resolve_topic(vault, cwd=cwd)
                except storage.UnregisteredProject:
                    pass
                else:
                    print(json.dumps({"topic": name, "wiki": str(topic), "created": False}, ensure_ascii=False))
                    return 0
                top = storage.git(cwd, "rev-parse", "--show-toplevel")
                if not top and args.project_root is None:
                    parser.error("non-Git project: specify its development root with --project-root")
                args.project_root = Path(top) if top else cwd
                base = re.sub(r"[^\w.-]+", "-", args.project_root.name).strip(".-") or "project"
                args.topic = base
                used = {n.casefold() for n in storage.read_registry(vault).keys() | storage.shared_topics(vault).keys()}
                suffix = 2
                while args.topic.casefold() in used | storage.HUB_NAMES or os.path.lexists(vault / args.topic):
                    args.topic = f"{base}-{suffix}"
                    suffix += 1
                args.shared = False
            review = []

            def initialize(topic):
                storage.init_obsidian(vault)
                with storage.locked_topic(topic):
                    if not args.shared:
                        storage.init_obsidian(topic)
                    indexes(topic, args.topic, not args.shared, review, obsidian_sources=obsidian_sources)

            topic = storage.bind_topic(vault, args.topic, args.project_root, args.shared,
                                       initialize=initialize)
            if not args.shared and not storage.WINDOWS:
                storage.ensure_project_link(vault, args.topic, topic)
            vault_index(vault)
        result = {"topic": args.topic, "wiki": str(topic)}
        if args.cmd == "ensure":
            result["created"] = True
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
            result = put(topic, args) if args.cmd == "put" else {"topic": name, "wiki": str(topic)}
            if args.cmd == "put":
                doc = read_article(topic, article_path(topic, args.id))[0]
                insights.snapshot(vault, name, topic, doc, insights.checkout(vault, name))
            indexes(topic, name, project, obsidian_sources=obsidian_sources)
        # Registration alone changes global navigation. Ordinary puts only write local files.
        if args.cmd == "index":
            with storage.lock_file(vault / ".registry.lock"):
                vault_index(vault)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        sys.exit(cli())
    except (ValueError, TypeError, KeyError, OSError) as error:
        print(f"wiki: {error}", file=sys.stderr)
        sys.exit(1)
