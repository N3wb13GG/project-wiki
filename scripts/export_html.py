#!/usr/bin/env python3
"""Export one project's compiled Markdown articles to an offline HTML reader."""

import argparse
import base64
import hashlib
import html
import os
import posixpath
import re
import sys
import tempfile
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import wiki
import wiki_storage as storage

ASSETS = Path(__file__).resolve().parents[1] / "assets" / "html"
sys.path.insert(0, str(ASSETS / "mistune-3.4.0-py3-none-any.whl"))
import mistune

E = html.escape
WIKI_LINK = r"!?\[\[(?P<wiki_target>[^\]\n|]+)(?:\|(?P<wiki_label>[^\]\n]+))?\]\]"


def obsidian_links(md):
    def inline(inline_parser, match, state):
        state.append_token({"type": "obsidian_link", "attrs": {
            "target": match.group("wiki_target"), "label": match.group("wiki_label"),
        }})
        return match.end()
    md.inline.register("obsidian_link", WIKI_LINK, inline, before="link")


def anchor(*parts):
    return "w-" + hashlib.sha256("\0".join(parts).encode()).hexdigest()[:18]


def plain_markup(rendered):
    return html.unescape(re.sub(r"<[^>]*>", "", rendered)).strip()


def label_key(value):
    return " ".join(value.split()).casefold()


class Targets:
    def __init__(self, docs, topic):
        self.topic = topic
        self.docs = {doc["id"]: doc for doc in docs}
        self.names = defaultdict(set)
        self.headings = defaultdict(dict)
        for doc in docs:
            for name in [doc["title"], doc["id"].split("/")[-1], *doc.get("aliases", [])]:
                self.names[label_key(name)].add(doc["id"])

    def resolve_page(self, current, filename, is_wiki):
        if not filename:
            return current
        path = filename.removesuffix(".md").removeprefix(f"topics/{self.topic}/")
        relative = posixpath.normpath(posixpath.join(posixpath.dirname(current), path))
        page = next((key for key in (path, relative) if key in self.docs), None)
        if page is None and is_wiki:
            candidates = self.names.get(label_key(path), set())
            page = next(iter(candidates)) if len(candidates) == 1 else None
        return page

    def locate(self, current, value, is_wiki):
        filename, _, heading = unquote(value).partition("#")
        page = self.resolve_page(current, filename, is_wiki)
        if not page:
            return None
        if not heading:
            return anchor(page)
        return self.headings[page].get(label_key(heading))


class Renderer(mistune.HTMLRenderer):
    def __init__(self, targets, doc):
        super().__init__(escape=True)
        self.targets = targets
        self.doc = doc
        self.page = doc["id"]
        self.counts = defaultdict(int)
        self.has_diagram = False

    def heading(self, text, level, **attrs):
        title = plain_markup(text)
        key = label_key(title)
        if level == 1 and title == self.doc["title"] and not self.counts[key]:
            self.counts[key] += 1
            self.targets.headings[self.page].setdefault(key, anchor(self.page))
            return ""
        self.counts[key] += 1
        target = anchor(self.page, key, str(self.counts[key]))
        self.targets.headings[self.page].setdefault(key, target)
        rank = min(6, level + 2)
        return f'<h{rank} id="{target}">{text}</h{rank}>\n'

    def obsidian_link(self, target, label=None):
        dest = self.targets.locate(self.page, target, True)
        text = E(label or target.rsplit("/", 1)[-1])
        return f'<a href="#{dest}">{text}</a>' if dest else text

    def link(self, text, url, title=None):
        url = html.unescape(url)
        parsed = urlsplit(url)
        if parsed.scheme in {"http", "https"} and parsed.netloc:
            return f'<a href="{E(url)}" rel="noreferrer noopener">{text}</a>'
        dest = self.targets.locate(self.page, url, False)
        return f'<a href="#{dest}">{text}</a>' if dest else text

    def image(self, text, url, title=None):
        return E(plain_markup(text) or "画像")

    def block_quote(self, text):
        match = re.match(r"<p>\[!(\w+)\][+-]?([^\n<]*)(?:\n|</p>)", text, flags=re.I)
        if not match:
            return super().block_quote(text)
        kind, title = match.groups()
        remainder = text[match.end():]
        if match.group(0).endswith("\n"):
            remainder = "<p>" + remainder
        return f'<aside class="{E(kind.lower())}"><strong>{title.strip() or E(kind.upper())}</strong>{remainder}</aside>\n'

    def block_code(self, code, info=None):
        if (info or "").strip().lower() != "mermaid":
            return super().block_code(code, info)
        self.has_diagram = True
        return (f'<figure class="diagram"><div class="diagram-view"></div><details open>'
                f'<summary>図のソース</summary><pre><code>{E(code)}</code></pre></details></figure>\n')


def markdown(doc, targets):
    renderer = Renderer(targets, doc)
    md = mistune.create_markdown(renderer=renderer, plugins=["table", "strikethrough", obsidian_links])
    result = md(doc["body"])
    return result.replace("<table>", '<div class="table-wrap"><table>').replace("</table>", "</table></div>"), renderer.has_diagram


def uses_table(docs):
    rows = []
    for doc in docs:
        if doc.get("status") == "pending":
            continue
        for use in doc["uses"]:
            cells = [E(use["purpose"]), f'<a href="#{anchor(doc["id"])}">{E(doc["title"])}</a>',
                     E(use["when"]), f'<code>{E(use["example"])}</code>', E(use.get("environment") or "未確認")]
            rows.append((use["purpose"], "<tr>" + "".join(f"<td>{cell}</td>" for cell in cells) + "</tr>"))
    if not rows:
        return ""
    cols = "".join(f'<th scope="col">{label}</th>' for label in ("用途", "ツール", "選ぶ条件", "実行例", "確認環境"))
    return ('<div class="table-wrap"><table><thead><tr>' + cols + "</tr></thead><tbody>" +
            "".join(row for _, row in sorted(rows)) + "</tbody></table></div>")


def load_docs(topic, ids):
    if ids:
        docs = [wiki.read_article(topic, wiki.article_path(topic, ident))[0]
                for ident in dict.fromkeys(ids)]
    else:
        docs = wiki.articles(topic)
    return sorted(docs, key=lambda d: (list(wiki.CATEGORIES).index(d["category"]), d["title"], d["id"]))


def script_policy(scripts):
    hashes = ["'sha256-" + base64.b64encode(hashlib.sha256(s.encode()).digest()).decode() + "'" for s in scripts]
    return ("default-src 'none'; base-uri 'none'; object-src 'none'; connect-src 'none'; "
            "style-src 'unsafe-inline'; img-src data:; font-src data:; script-src " + (" ".join(hashes) or "'none'"))


def diagram_scripts():
    bundle = (ASSETS / "mermaid.min.js").read_text(encoding="utf-8")
    # Escape the HTML script end token even inside bundled JS strings and comments.
    bundle = re.sub(r"</script", lambda m: r"<\/" + m[0][2:], bundle, flags=re.I)
    license_text = (ASSETS / "mermaid.LICENSE").read_text(encoding="utf-8")
    bundle = "/*! " + license_text.replace("*/", "* /") + " */\n" + bundle
    runner = (ASSETS / "diagrams.js").read_text(encoding="utf-8")
    return [bundle, runner]


def generate(name, docs, now):
    targets = Targets(docs, name)
    for doc in docs:
        targets.headings[doc["id"]][label_key(doc["title"])] = anchor(doc["id"])
        markdown(doc, targets)
    sections = []
    toc = []
    need_mermaid = False
    tool_rows = uses_table(docs)
    if tool_rows:
        toc.append('<li><a href="#tool-guide">ツール用途別早見表</a></li>')
        sections.append('<section id="tool-guide"><h2>ツール用途別早見表</h2>' + tool_rows + "</section>")
    for doc in docs:
        article, has_diagram = markdown(doc, targets)
        need_mermaid |= has_diagram
        ident = anchor(doc["id"])
        title = E(doc["title"])
        toc.append(f'<li><a href="#{ident}">{title}</a></li>')
        tags = "　".join("#" + E(tag) for tag in doc["tags"])
        meta = f'{wiki.CATEGORIES[doc["category"]]}　{tags}'.strip()
        if doc.get("status") == "pending":
            meta += "　確認保留"
        sections.append(f'<section id="{ident}"><h2>{title}</h2><p class="byline">{meta}</p>'
                        f'<p class="question">{E(doc["question"])}</p><article>{article}</article>'
                        '<a class="back" href="#top">目次へ戻る</a></section>')
    scripts = diagram_scripts() if need_mermaid else []
    values = {"TITLE": E(name) + " Wiki", "META": f'{len(docs)} 記事 · {now:%Y-%m-%d %H:%M JST}',
              "TOC": "".join(toc), "CONTENT": "\n".join(sections), "FOOTER": "出力元　" + E(name),
              "POLICY": E(script_policy(scripts)), "SCRIPTS": "".join("<script>" + s + "</script>" for s in scripts)}
    template = (ASSETS / "page.html").read_text(encoding="utf-8")
    return re.sub(r"\{\{([A-Z]+)\}\}", lambda m: values[m[1]], template)


def save(payload, output, store, name, now):
    if output:
        dest = output.expanduser().absolute()
        if dest.suffix.lower() != ".html":
            raise ValueError("--output expects an .html file")
        base = dest.parent
    else:
        base = wiki.safe_path(store, "exports", now.strftime("%Y-%m-%d"))
    base.mkdir(parents=True, exist_ok=True)
    # Publish a complete snapshot, with exclusive creation even across concurrent exports.
    with tempfile.NamedTemporaryFile(dir=base, prefix=".wiki-html-", delete=False) as handle:
        temp = Path(handle.name)
    try:
        temp.write_text(payload, encoding="utf-8")
        for i in range(10000):
            if not output:
                suffix = "" if i == 0 else f"-{i}"
                dest = base / f"{name}_{now:%H-%M}{suffix}.html"
            try:
                if storage.WINDOWS:
                    os.rename(temp, dest)  # Windows rename refuses existing targets.
                else:
                    os.link(temp, dest)
                return dest
            except FileExistsError:
                if output:
                    raise
        raise ValueError("too many output name collisions")
    finally:
        temp.unlink(missing_ok=True)


def export(vault, topic_name, article_ids, output):
    name, topic = storage.resolve_topic(vault, topic_name)
    with storage.locked_topic(topic):
        docs = load_docs(topic, article_ids)
    if not docs:
        raise ValueError("topic has no compiled articles")
    try:
        zone = ZoneInfo("Asia/Tokyo")
    except ZoneInfoNotFoundError:
        zone = timezone(timedelta(hours=9), "JST")
    now = datetime.now(zone)
    return save(generate(name, docs, now), output, topic, name, now)


def main():
    if storage.WINDOWS:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("topic", nargs="?", help="registered topic; defaults to the working project")
    p.add_argument("article", nargs="*")
    p.add_argument("--vault", type=Path, default=storage.default_hub())
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    os.umask(0o077)
    vault = storage.checked(a.vault.expanduser())
    print(export(vault, a.topic, a.article, a.output))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError) as error:
        sys.exit(f"HTML export: {error}")
