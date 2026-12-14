"""Map project file links into the shared Obsidian vault."""
import os
import re
from collections import Counter
from pathlib import PurePosixPath
from urllib.parse import quote, unquote, unquote_to_bytes


NAMESPACE = "../_project-files/"
PORTABLE_LABEL = "元のパス"
OLD_HELP = "Obsidian ではファイル名をクリックして開く。行番号付きの項目は、開いたソースで表示された行番号を探す。元のパスはプロジェクト内の相対リンク。"
HELP = "Obsidian ではファイル名からこのプロジェクトのファイルを開く。リンクのないパスはプロジェクト内の位置を示す。行番号付きの項目は、開いたソースで表示された行番号を探す。"
PRIVATE_DIRS = {".git", ".ssh", ".gnupg", ".vs", ".temp", "node_modules", "project-wiki"}
PRIVATE_TYPES = {".key", ".pem", ".p12", ".pfx", ".sqlite", ".vsidx", ".kdbx"}
DEVICE = re.compile(r"(?i)(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\.|$)")
LINK = re.compile(r"\[((?:\\.|[^\]\\])*)\]\(([^\s)]+)\)")
PORTABLE = re.compile(r"(?P<path>\.\./[^#\s)]+)(?:#L(?P<line>\d+))?$")
EVIDENCE = re.compile(r"^  - (?:処理例|ルート設定|ソース内の定義例|SQL の変更対象例|相対 import の記述箇所)　")
LABEL = r"(?:\\.|[^\]\\])*"
OLD_DUAL = re.compile(r" \[" + PORTABLE_LABEL + r"\]\((?P<original>[^\s)]+)\)")
PATH_LABEL = PORTABLE_LABEL + r" `(?P<original>[^`\s)]+)`"
QUALIFIED = re.compile(r" \[" + PATH_LABEL + r"\]\(\.\./_project-files/[^\s)]+\)")
ORIGINAL = re.compile(r" <!-- project-wiki-source: (?P<original>\.\./[^\s>)]+) -->")
UNLINKED = re.compile(r"- \*\*(?P<label>(?:\\.|[^\\])*?)\*\* （`(?P<original>\.\./[^`\s)]+)`）")
EVIDENCE_LINK = re.compile(
    r"\[(?P<label>" + LABEL + r")\]\("
    r"(?P<target>\.\./[^#\s)]+(?:#L\d+)?)\)"
    r"(?: \[" + PORTABLE_LABEL + r"\]\((?P<legacy>\.\./[^#\s)]+#L\d+)\))?"
)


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
    literal = UNLINKED.match(line)
    if literal:
        return literal["label"], literal["original"], None, literal.end()
    match = LINK.match(line, 2) if line.startswith("- ") else None
    if match is None:
        return None
    target = match[2]
    suffix = match.end()
    display = None
    if target.startswith(NAMESPACE):
        display = target
        original = ORIGINAL.match(line, suffix) or QUALIFIED.match(line, suffix) or OLD_DUAL.match(line, suffix)
        if original:
            target, suffix = original["original"], original.end()
        else:
            _, separator, path = display[len(NAMESPACE):].partition("/")
            if not separator or not path:
                return None
            target = "../" + path
    portable = PORTABLE.fullmatch(target)
    if portable is None or portable["line"] is not None:
        return None
    return match[1], target, display, suffix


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


GROUP_NOTE = "共通説明（以下のファイル）"
FILE_NAME = "{ファイル名}"


def descriptions(text):
    result = {}
    shared = ""
    for line in text.splitlines():
        if line.startswith(GROUP_NOTE + " — "):
            shared = line[len(GROUP_NOTE):]
            continue
        row = source_row(line)
        if row:
            _, target, _, suffix = row
            note = line[suffix:]
            if shared and not note:
                name = os.fsdecode(unquote_to_bytes(target.rsplit("/", 1)[-1]))
                note = shared.replace(FILE_NAME, name)
            result[target] = note
        else:
            shared = ""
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

    def render(label, original):
        try:
            display = targets.get(decoded_source(original))
        except UnicodeError:
            display = None
        if not display:
            return f"**{label}** （`{original}`）"
        url = namespace + quote(display, safe="/")
        metadata = f" <!-- project-wiki-source: {original} -->" if original != "../" + quote(display, safe="/") else ""
        return f"[{label}]({url}){metadata}"

    def replace_evidence(match):
        target = match["legacy"] or match["target"]
        portable = PORTABLE.fullmatch(target)
        if portable is None or portable["line"] is None or target.startswith(NAMESPACE):
            return match[0]
        return render(match["label"], target)

    result = []
    for line in text.splitlines(keepends=True):
        row = source_row(line)
        if row:
            label, original, _, suffix = row
            line = "- " + render(label, original) + line[suffix:]
        elif EVIDENCE.match(line):
            line = EVIDENCE_LINK.sub(replace_evidence, line)
        result.append(line)
    updated = "".join(result).replace(OLD_HELP + "\n", HELP + "\n", 1)
    if HELP not in updated:
        title = "# ファイル一覧\n\n"
        updated = updated.replace(title, title + HELP + "\n\n", 1)
    return updated
