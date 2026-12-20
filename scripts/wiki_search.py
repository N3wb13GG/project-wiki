#!/usr/bin/env python3
"""Read-only, project-scoped text and explicit file-reference search."""

import argparse
import ast
import json
import os
import re
import stat
import subprocess
import sys
from collections import deque
from pathlib import Path
from urllib.parse import unquote, urlsplit

from obsidian_catalog import LINK, catalog_source_links
from project_inventory import scan_args
from wiki_storage import (
    WINDOWS,
    checked,
    default_hub,
    git,
    project_location,
    read_registry,
)

INDEX_BYTES = 4 * 1024 * 1024
FILE_BYTES = 256 * 1024
SEARCH_BYTES = 16 * 1024 * 1024
MAX_PATHS = 4096
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
CODE = re.compile(r"(`+)(.*?)\1")


class ScopeError(ValueError):
    pass


class FileLimit(ScopeError):
    pass


def workspace(vault=None):
    current = checked(Path.cwd())
    registry = read_registry(checked(default_hub() if vault is None else vault))
    name, root = project_location(registry, current)
    if name is not None:
        return checked(root), registry[name].get("store", "wiki")
    checkout = git(current, "rev-parse", "--show-toplevel")
    if not checkout or not current.is_relative_to(checkout):
        raise ScopeError("current directory does not identify a project")
    return checked(Path(checkout)), "project-wiki"


def confined(root, path):
    normalized = Path(os.path.abspath(path))
    if not normalized.is_relative_to(root) or any(
        part.casefold() == ".git" for part in normalized.relative_to(root).parts
    ):
        raise ScopeError("path is outside the project")
    canonical = checked(normalized)
    if not canonical.is_relative_to(root):
        raise ScopeError("path is outside the project")
    return canonical


def explicit(root, value):
    path = Path(value)
    if path.anchor or ".." in path.parts:
        raise ScopeError("use a path relative to the current project root")
    full = confined(root, root / path)
    if not full.exists():
        raise ScopeError(f"path is unavailable: {value}")
    return full


def read_text(path, maximum):
    flags = os.O_RDONLY
    if WINDOWS:
        flags |= os.O_BINARY
    else:
        flags |= os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ScopeError("requested path is not a regular file")
        if info.st_size > maximum:
            raise FileLimit(f"file exceeds the search size limit: {path.name}")
        data = stream.read(maximum + 1)
    if len(data) > maximum:
        raise FileLimit(f"file exceeds the search size limit: {path.name}")
    if b"\0" in data:
        return "", len(data)
    return data.decode("utf-8-sig", errors="replace"), len(data)


def uncatalogued(root, wiki_dir, area, recursive):
    """未登録の checkout でも FILES.md の生成と同じ除外規則を適用する。"""
    # サブディレクトリを rg に直接渡すとルート側の .gitignore が適用されない。
    args = scan_args(wiki_dir)
    if not recursive:
        args.extend(["--max-depth", str(len(area.relative_to(root).parts) + 1)])
    selected = []
    size = 0
    with subprocess.Popen(args, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        try:
            tail = b""
            for chunk in iter(lambda: proc.stdout.read(65536), b""):
                paths = (tail + chunk).split(b"\0")
                tail = paths.pop()
                for raw in paths:
                    path = root / os.fsdecode(raw)
                    if not path.is_relative_to(area):
                        continue
                    size += len(raw) + 1
                    if len(selected) >= MAX_PATHS or size > INDEX_BYTES:
                        raise ScopeError("too many paths; narrow the search with in")
                    selected.append(path)
            if tail or proc.wait() not in (0, 1):
                raise ScopeError("cannot enumerate project files")
        finally:
            if proc.poll() is None:
                proc.terminate()
    yield from sorted(selected)


def candidates(root, store, area, recursive):
    if area.is_file():
        yield area
        return

    # Use the compiled list for source candidates. The store itself is absent
    # from that list, so explicit Wiki scopes use their own directory listing.
    wiki_dir = root / store
    if not area.is_relative_to(wiki_dir):
        catalog = confined(root, wiki_dir / "FILES.md")
        if catalog.is_file():
            content, _ = read_text(catalog, INDEX_BYTES)
            for value, _ in catalog_source_links(content):
                path = Path(value)
                if not path.anchor and ".." not in path.parts:
                    full = root / path
                    in_area = full.is_relative_to(area) if recursive else full.parent == area
                    if in_area and all(part.casefold() != ".git" for part in path.parts):
                        yield full
            return
        yield from uncatalogued(root, wiki_dir, area, recursive)
        return

    queue = deque([area])
    seen = 0
    while queue:
        directory = queue.popleft()
        with os.scandir(directory) as entries:
            listing = []
            for entry in entries:
                seen += 1
                if seen > MAX_PATHS:
                    raise ScopeError("too many paths; narrow the search with in")
                if entry.name.casefold() != ".git":
                    listing.append(entry)
        for entry in sorted(listing, key=lambda item: item.name):
            path = Path(entry.path)
            if entry.is_symlink() or checked_candidate(root, path) is None:
                continue
            if entry.is_file(follow_symlinks=False):
                yield path
            elif recursive and entry.is_dir(follow_symlinks=False):
                queue.append(path)


def checked_candidate(root, path):
    try:
        return confined(root, path)
    except (ValueError, FileNotFoundError):
        return None


class Search:
    def __init__(self, root, store):
        self.root = root
        self.store = store
        self.bytes = 0
        self.files = 0

    def read(self, path):
        self.files += 1
        if self.files > MAX_PATHS or self.bytes >= SEARCH_BYTES:
            raise ScopeError("search budget exhausted; narrow the search with in")
        text, size = read_text(path, FILE_BYTES)
        self.bytes += size
        if self.bytes > SEARCH_BYTES:
            raise ScopeError("search budget exhausted; narrow the search with in")
        return text

    def paths(self, area, recursive):
        seen = set()
        for path in candidates(self.root, self.store, area, recursive):
            verified = checked_candidate(self.root, path)
            if verified is not None and verified not in seen and verified.is_file():
                if len(seen) >= MAX_PATHS:
                    raise ScopeError("too many paths; narrow the search with in")
                seen.add(verified)
                yield verified

    def find(self, area, query, recursive, ignore_case):
        needle = query.casefold() if ignore_case else query
        for path in self.paths(area, recursive):
            try:
                content = self.read(path)
            except FileLimit:
                if area.is_file():
                    raise
                continue
            for number, line in enumerate(content.splitlines(), 1):
                if needle in (line.casefold() if ignore_case else line):
                    yield path, number, path
                    break

    def edges(self, source):
        suffix = source.suffix.lower()
        if suffix == ".md":
            for line, target in markdown_links(self.read(source)):
                found = checked_candidate(self.root, source.parent / target)
                if found is not None and found.is_file():
                    yield found, line
        elif suffix == ".py":
            for line, targets in python_imports(self.read(source), source):
                for target in targets:
                    found = checked_candidate(self.root, target)
                    if found is not None and found.is_file():
                        yield found, line
                        break

    def references(self, action, subject, area):
        if action == "from":
            for target, line in self.edges(subject):
                if target.is_relative_to(area):
                    yield subject, line, target
        else:
            for path in self.paths(area, True):
                try:
                    for target, line in self.edges(path):
                        if target == subject:
                            yield path, line, target
                            break
                except FileLimit:
                    if area.is_file():
                        raise

    def trace(self, start, end, area):
        predecessors = {start: None}
        queue = deque([start])
        closest = start
        while queue:
            source = queue.popleft()
            if source == end:
                closest = end
                break
            for target, line in self.edges(source):
                if target in predecessors or not target.is_relative_to(area):
                    continue
                predecessors[target] = (source, line)
                queue.append(target)
                closest = target
                if len(predecessors) > MAX_PATHS:
                    raise ScopeError("trace budget exhausted; narrow the scope with in")
        chain = []
        node = closest
        while predecessors[node] is not None:
            source, line = predecessors[node]
            chain.append((source, line, node))
            node = source
        return list(reversed(chain)), closest == end


def markdown_links(text):
    fence = ""
    text = re.sub(r"<!--.*?(?:-->|$)", lambda match: re.sub(r"[^\n]", " ", match[0]),
                  text, flags=re.S)
    for line_no, line in enumerate(text.splitlines(), 1):
        marker = FENCE.match(line)
        if marker:
            token = marker[1]
            if not fence:
                fence = token
            elif token[0] == fence[0] and len(token) >= len(fence):
                fence = ""
            continue
        if fence or line.startswith(("    ", "\t")):
            continue
        for link in LINK.finditer(CODE.sub(lambda match: " " * len(match[0]), line)):
            try:
                target = urlsplit(link[2])
                path = Path(unquote(target.path, errors="strict"))
            except (ValueError, UnicodeError):
                continue
            if not (target.scheme or target.netloc or path.anchor or path == Path(".")):
                yield line_no, path


def python_imports(text, source):
    try:
        tree = ast.parse(text)
    except (ValueError, SyntaxError):
        return
    for node in sorted(ast.walk(tree), key=lambda item: getattr(item, "lineno", 0)):
        if not isinstance(node, ast.ImportFrom) or not 0 < node.level <= len(source.parents):
            continue
        parent = source.parents[node.level - 1]
        modules = [node.module] if node.module else [item.name for item in node.names if item.name != "*"]
        for module in modules:
            base = parent.joinpath(*module.split("."))
            yield node.lineno, (base / "__init__.py", base.with_suffix(".py"))


def parse(argv):
    parser = argparse.ArgumentParser(
        description=__doc__,
        usage="%(prog)s {find PATTERN | refs {to,from} PATH | trace START END} "
              "[in PATH] [-rn] [-i] [--limit N]",
    )
    parser.add_argument("-r", action="store_true", help="search nested directories with find")
    parser.add_argument("-n", action="store_true", help="show verified reference or match lines")
    parser.add_argument("-i", action="store_true", help="ignore case with find")
    parser.add_argument("--limit", type=int, default=3, help="maximum result paths (default: 3)")
    parser.add_argument("operands", nargs="+")
    args = parser.parse_intermixed_args(argv)
    verb, *terms = args.operands
    if verb not in ("find", "refs", "trace") or args.limit < 1:
        parser.error("expected find, refs or trace and a positive limit")
    count = 1 if verb == "find" else 2
    scope = "."
    if len(terms) == count + 2 and terms[-2] == "in":
        scope = terms.pop()
        terms.pop()
    if len(terms) != count or (verb == "refs" and terms[0] not in ("to", "from")):
        parser.error("invalid operands for " + verb)
    if verb != "find" and args.i:
        parser.error("-i applies only to literal find queries")
    if verb == "find" and not terms[0]:
        parser.error("find requires a nonempty query")
    return args, verb, terms, scope


def relative_label(root, path):
    name = path.relative_to(root).as_posix()
    if re.search(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff]", name):
        return json.dumps(name)
    return "./" + name if name in {"NONE", "MORE", "PARTIAL", "ERR SCOPE"} else name


def report(results, root, args, verb, direction=None, complete=True):
    printed = set()
    output = []
    for source, line, target in results:
        path = source if verb == "find" or direction == "to" else target
        if path in printed:
            continue
        if len(printed) == args.limit:
            output.append("MORE")
            break
        printed.add(path)
        result = relative_label(root, path)
        if args.n:
            result = f"{relative_label(root, source)}:{line}"
            if verb == "trace" or direction == "from":
                result += " -> " + relative_label(root, target)
        output.append(result)
    for line in output:
        print(line)
    if not printed and complete:
        print("NONE")
    if not complete:
        print("PARTIAL" if printed else "NONE")


def main(argv=None):
    if WINDOWS:
        sys.stdout.reconfigure(encoding="utf-8")
    args, verb, terms, scope = parse(argv)
    return execute(args, verb, terms, scope)


def execute(args, verb, terms, scope, vault=None):
    try:
        root, store = workspace(vault)
        search = Search(root, store)
        area = explicit(root, scope)
        if verb == "find":
            report(search.find(area, terms[0], args.r, args.i), root, args, verb)
        elif verb == "refs":
            subject = explicit(root, terms[1])
            if not subject.is_file():
                raise ScopeError("refs requires a file path")
            report(search.references(terms[0], subject, area), root, args, verb, terms[0])
        else:
            start, end = (explicit(root, item) for item in terms)
            if any(not item.is_file() or not item.is_relative_to(area) for item in (start, end)):
                raise ScopeError("trace requires two file paths inside its scope")
            if start == end:
                print(relative_label(root, start))
            else:
                edges, complete = search.trace(start, end, area)
                if edges and not args.n:
                    edges = [(start, 0, start), *edges]
                report(edges, root, args, verb, complete=complete)
    except (OSError, ValueError, RuntimeError):
        print("ERR SCOPE")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
