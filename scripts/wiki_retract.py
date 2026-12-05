"""Local, value-free reporting and redaction of recognizable credentials."""
import hashlib
import os
import re
from datetime import date
from pathlib import Path

from wiki_storage import atomic_write, checked

CREDENTIAL = re.compile(
    r"-----BEGIN (?P<kind>(?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY)-----"
    r"(?:[A-Za-z0-9+/= \t\r\n]|\\[rn])+-----END (?P=kind)-----"
    r"|(?<![\w-])(?:gh[pousr]_[A-Za-z0-9]{36,255}|github_pat_[A-Za-z0-9_]{50,255}"
    r"|sk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{32,255}"
    r"|xox[baprs]-[A-Za-z0-9-]{20,255})(?![\w-])"
)
MASK = "REDACTED"


def redact_input(value):
    if isinstance(value, str):
        return CREDENTIAL.sub(MASK, value)
    if isinstance(value, list):
        return [redact_input(item) for item in value]
    if isinstance(value, dict):
        return {key: redact_input(item) for key, item in value.items()}
    return value


def retract(root, apply, article_paths, lint_article):
    originals, rewritten, addressed = {}, {}, {}
    matches = 0
    touched = []
    for folder, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if not d.startswith('.') and not (Path(folder) / d).is_symlink()]
        for name in files:
            path = Path(folder) / name
            if name.startswith('.') or path.is_symlink() or path.suffix.lower() not in {
                '.md', '.txt', '.json', '.csv', '.jsonl', '.yaml', '.yml', '.html', '.log'
            }:
                continue
            checked(path)
            data = path.read_bytes()
            text = data.decode('utf-8')
            cleaned, count = CREDENTIAL.subn(MASK, text)
            if count:
                matches += count
                touched.append(CREDENTIAL.sub(MASK, path.relative_to(root).as_posix()))
            originals[path] = data
            rewritten[path] = cleaned.encode()
            if path.parent in (root / 'raw/evidence', root / 'raw/article-history'):
                stem = name.split('.')[0]
                if re.fullmatch('[a-f0-9]{64}', stem):
                    addressed[path] = stem

    # Resolve references to changed, content-addressed snapshots before publishing articles.
    replacements = {}
    for _ in range(len(addressed) + 1):
        changed = False
        for path, old in addressed.items():
            data = rewritten[path]
            for source, dest in replacements.items():
                data = data.replace(source.encode(), dest.encode())
            if data != originals[path]:
                new = hashlib.sha256(data).hexdigest()
                if replacements.get(old) != new:
                    replacements[old] = new
                    changed = True
        if not changed:
            break
    else:
        raise ValueError("cyclic references among redacted snapshots")

    articles = set(article_paths(root))
    writes, obsolete = {}, []
    for path, data in rewritten.items():
        for old, new in replacements.items():
            data = data.replace(old.encode(), new.encode())
        if data == originals[path]:
            continue
        dest = path
        if path in addressed:
            dest = path.with_name(path.name.replace(addressed[path], replacements[addressed[path]], 1))
            if dest.exists() and dest.read_bytes() != data:
                raise ValueError("snapshot destination conflict")
            obsolete.append(path)
        if path in articles:
            header, sep, body = data.partition(b'\n---')
            header = re.sub(rb'(?m)^updated: [^\r\n]+', b'updated: ' + date.today().isoformat().encode(), header)
            data = header + sep + body
            lint_article(data.decode('utf-8-sig'), path, root)
        writes[dest] = data
    if apply:
        for path, data in sorted(writes.items(), key=lambda p: p[0] in originals):
            atomic_write(path, data)
        for path in obsolete:
            path.unlink(missing_ok=True)
    return {"applied": apply, "matches": matches, "matched_files": sorted(touched),
            "files_to_write": len(writes)}
