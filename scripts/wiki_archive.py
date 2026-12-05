"""Project lifecycle and inactivity checks for the daily archive job."""
import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path
import subprocess

from wiki_storage import atomic_write, checked

DAYS = 90


def load(vault):
    path = checked(vault / "archived.json")
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    if isinstance(data, list):
        data = {"archived": data}
    return {"archived": set(data["archived"]), "completed": set(data.get("completed", [])),
            "restored": data.get("restored", {})}


def save(vault, state):
    data = dict(state, archived=sorted(state["archived"]), completed=sorted(state["completed"]))
    atomic_write(checked(vault / "archived.json"), (json.dumps(data, indent=2) + "\n").encode())


def git(root, *args):
    result = subprocess.run(["git", "--no-optional-locks", "-C", str(root), *args],
                            capture_output=True, check=True, timeout=60)
    return result.stdout.strip()


def inactive(store, restored):
    cutoff = date.today() - timedelta(days=DAYS)
    if restored and date.fromisoformat(restored) > cutoff:
        return False
    if not store.is_dir():
        return False
    def fail(error):
        raise error
    seen = False
    for folder, dirs, files in os.walk(store, onerror=fail):
        dirs[:] = [name for name in dirs if not name.startswith(".")]
        for name in files:
            path = Path(folder) / name
            if name.startswith(".") or path.is_symlink():
                continue
            seen = True
            if datetime.fromtimestamp(path.stat().st_mtime).date() > cutoff:
                return False
            if path.is_relative_to(store / "wiki") and path.suffix.lower() == ".md":
                header = path.read_text(encoding="utf-8-sig").split("\n---", 1)[0]
                for line in header.splitlines():
                    if line.startswith("updated:") and date.fromisoformat(line[8:].strip().strip('"\'')) > cutoff:
                        return False
    if not seen:
        return False
    root = store.parent
    if git(root, "status", "--porcelain", "--untracked-files=all"):
        return False
    timestamps = git(root, "for-each-ref", "--format=%(committerdate:unix)").splitlines()
    timestamps.append(git(root, "log", "-1", "--format=%ct", "HEAD"))
    return all(datetime.fromtimestamp(int(stamp)).date() <= cutoff for stamp in timestamps if stamp)
