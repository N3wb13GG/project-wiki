"""Map project file links into the shared Obsidian vault."""
import os
import re
from collections import Counter
from pathlib import PurePosixPath
from urllib.parse import quote, unquote


NAMESPACE = "../_project-files/"
PORTABLE_LABEL = "元のパス"
HELP = "Obsidian ではファイル名をクリックして開く。行番号付きの項目は、開いたソースで表示された行番号を探す。元のパスはプロジェクト内の相対リンク。"
PRIVATE_DIRS = {".git", ".ssh", ".gnupg", ".vs", ".temp", "node_modules", "project-wiki"}
PRIVATE_TYPES = {".key", ".pem", ".p12", ".pfx", ".sqlite", ".vsidx", ".kdbx"}
DEVICE = re.compile(r"(?i)(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\.|$)")
LINK = re.compile(r"\[((?:\\.|[^\]\\])*)\]\(([^\s)]+)\)")
PORTABLE = re.compile(r"(?P<path>\.\./[^#\s)]+)(?:#L(?P<line>\d+))?$")
EVIDENCE = re.compile(r"^  - (?:処理例|ルート設定|ソース内の定義例|SQL の変更対象例|相対 import の記述箇所)　")
DUAL = re.compile(r" \[" + PORTABLE_LABEL + r"\]\(([^\s)]+)\)")


def relative_parts(path):
    parts = path.split("/")
    if any(not part or part in {".", ".."} or part.endswith((" ", "."))
           or any(ord(c) < 32 or c in '\\:*?"<>|' for c in part) or DEVICE.match(part)
           for part in parts):
        raise ValueError("invalid Windows path")
    return parts


def allowed_source_parts(path):
    parts = relative_parts(path)
    folded = [part.casefold() for part in parts]
    filename = folded[-1]
    if (any(part in PRIVATE_DIRS for part in folded)
            or (filename.startswith(".env") and not filename.endswith(".example"))
            or PurePosixPath(filename).suffix in PRIVATE_TYPES):
        raise ValueError("private source path")
    return parts


def display_parts(parts):
    display = ["_" + part if part.startswith(".") else part for part in parts]
    if not PurePosixPath(parts[-1]).suffix:
        display[-1] += ".txt"
    return display


def source_row(line):
    match = LINK.match(line, 2) if line.startswith("- ") else None
    if match is None:
        return None
    target = match[2]
    suffix = match.end()
    display = None
    if target.startswith(NAMESPACE):
        fallback = DUAL.match(line, suffix)
        if fallback is None:
            return None
        display, target, suffix = target, fallback[1], fallback.end()
    portable = PORTABLE.fullmatch(target)
    if portable is None or portable["line"] is not None:
        return None
    return match, target, display, suffix


def decoded_source(target):
    path = PORTABLE.fullmatch(target)["path"][3:]
    return unquote(path, errors="strict")


def catalog_source_links(text):
    for line in text.splitlines():
        row = source_row(line)
        if row:
            try:
                _, original, display, _ = row
                yield decoded_source(original), unquote(display, errors="strict") if display else None
            except UnicodeError:
                continue


def descriptions(text):
    result = {}
    for line in text.splitlines():
        row = source_row(line)
        if row:
            _, target, _, suffix = row
            result[target] = line[suffix:]
    return result


def source_mapping(paths):
    candidates = {}
    folded_prefixes = {}
    conflicts = set()
    for path in paths:
        try:
            display = display_parts(allowed_source_parts(path))
        except ValueError:
            continue
        candidates[path] = display
        for size in range(1, len(display) + 1):
            prefix = tuple(display[:size])
            key = tuple(part.casefold() for part in prefix)
            if key in folded_prefixes and folded_prefixes[key] != prefix:
                conflicts.add(key)
            folded_prefixes[key] = prefix

    files = Counter(tuple(part.casefold() for part in display) for display in candidates.values())
    return {
        path: "/".join(display) for path, display in candidates.items()
        if files[tuple(part.casefold() for part in display)] == 1
        and not any(
            tuple(part.casefold() for part in display[:size]) in conflicts
            or (size < len(display) and tuple(part.casefold() for part in display[:size]) in files)
            for size in range(1, len(display) + 1)
        )
    }


def add_source_links(text, name):
    paths = set(path for path, _ in catalog_source_links(text))
    targets = source_mapping(paths)
    namespace = NAMESPACE + quote(name, safe="") + "/"

    def replace(match):
        portable = PORTABLE.fullmatch(match[2])
        if portable is None:
            return match[0]
        try:
            display = targets.get(decoded_source(match[2]))
        except UnicodeError:
            display = None
        if not display:
            return match[0]
        url = namespace + quote(display, safe="/")
        return f"[{match[1]}]({url}) [{PORTABLE_LABEL}]({match[2]})"

    result = []
    for line in text.splitlines(keepends=True):
        row = source_row(line)
        if row and row[2] is None:
            match = row[0]
            line = line[:match.start()] + replace(match) + line[match.end():]
        elif EVIDENCE.match(line):
            line = re.sub(
                r"\[((?:\\.|[^\]\\])*)\]\((\.\./[^#\s)]+#L\d+)\)"
                r"(?! \[" + PORTABLE_LABEL + r"\])",
                lambda match: match[0] if match[1] == PORTABLE_LABEL else replace(match),
                line,
            )
        result.append(line)
    updated = "".join(result)
    if HELP not in updated:
        title = "# ファイル一覧\n\n"
        updated = updated.replace(title, title + HELP + "\n\n", 1)
    return updated
