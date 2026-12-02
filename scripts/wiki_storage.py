"""Resolve registered project-local Wiki stores and shared hub topics on Arch."""

import contextlib
import fcntl
import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlsplit


def default_hub():
    return Path.home() / ".project-wiki"


def slug(value):
    if not re.fullmatch(r"[\w][\w.-]*", value, re.UNICODE) or value.endswith("."):
        raise ValueError(f"invalid topic slug: {value!r}")
    return value


def checked(path):
    absolute = Path(os.path.abspath(path))
    if absolute.resolve() != absolute:
        raise ValueError(f"unexpected symlink: {absolute}")
    return absolute


def atomic_write(path, data):
    checked(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_bytes() == data:
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".wiki-", delete=False) as tmp:
        temp_path = Path(tmp.name)
        try:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
        except BaseException:
            temp_path.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp_path, path)
    finally:
        temp_path.unlink(missing_ok=True)


def init_obsidian(store):
    config = checked(store / ".obsidian")
    config.mkdir(exist_ok=True)
    app = checked(config / "app.json")
    try:
        with app.open("x", encoding="utf-8") as stream:
            stream.write("{}\n")
    except FileExistsError:
        if not app.is_file():
            raise ValueError(f"expected Obsidian settings file: {app}")
    ignore = checked(config / ".gitignore")
    existing = ignore.read_bytes() if ignore.exists() else b""
    missing = [rule for rule in (b"/workspace.json", b"/workspace-mobile.json")
               if rule not in existing.splitlines()]
    if missing:
        separator = b"\n" if existing and not existing.endswith(b"\n") else b""
        atomic_write(ignore, existing + separator + b"\n".join(missing) + b"\n")


@contextlib.contextmanager
def lock_file(path):
    checked(path)
    with path.open("a") as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        yield


def locked_topic(topic):
    return lock_file(topic / ".article-writer.lock")


def read_registry(hub):
    path = checked(hub / "projects.json")
    if not path.exists():
        return {}
    data = json.loads(path.read_text())
    if data.get("version") != 1 or not isinstance(data.get("projects"), dict):
        raise ValueError(f"invalid registry: {path}")
    for name, entry in data["projects"].items():
        slug(name)
        if isinstance(entry, dict) and entry.get("store", "wiki") not in ("wiki", "project-wiki"):
            raise ValueError(f"invalid store for {name}")
        if not isinstance(entry, dict) or not Path(entry.get("root", "")).is_absolute():
            raise ValueError(f"invalid project root for {name}")
    return data["projects"]


def shared_topics(hub):
    topics = checked(hub / "topics")
    if not topics.exists():
        return {}
    return {p.name: p for p in sorted(topics.iterdir())
            if not p.name.startswith(".") and not p.is_symlink() and p.is_dir()}


def registered_store(entry):
    return checked(Path(entry["root"]) / entry.get("store", "wiki"))


def git(cwd, *args):
    answer = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
    return answer.stdout.strip() if not answer.returncode else ""


def repo_identity(root):
    remote = git(root, "remote", "get-url", "origin")
    if remote:
        # Use a digest of repository identity. Never put URL credentials in the registry.
        if "://" in remote:
            parsed = urlsplit(remote)
            remote = (parsed.hostname or "") + "/" + parsed.path.lstrip("/")
        elif ":" in remote and "@" in remote.split(":", 1)[0]:
            host, path = remote.split(":", 1)
            remote = host.rsplit("@", 1)[-1] + "/" + path
        token = remote.rstrip("/").removesuffix(".git")
    else:
        token = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return hashlib.sha256(token.encode()).hexdigest() if token else ""


def resolve_topic(hub, name=None, cwd=None):
    hub = checked(hub)
    cwd = Path(cwd or Path.cwd()).resolve()
    registry = read_registry(hub)
    shared = shared_topics(hub)
    if not name:
        locations = [(len(Path(record["root"]).parts), key) for key, record in registry.items()
                     if cwd.is_relative_to(record["root"])]
        locations += [(len(p.parts), key) for key, p in shared.items() if cwd.is_relative_to(p)]
        if locations:
            name = max(locations)[1]
        else:
            identity = repo_identity(cwd)
            matches = [key for key, entry in registry.items()
                       if identity and identity == entry.get("identity")]
            if len(matches) != 1:
                raise ValueError("current directory does not identify one registered project; specify its topic")
            name = matches[0]
    slug(name)
    if name in registry:
        target = registered_store(registry[name])
    elif name in shared:
        target = shared[name]
    else:
        raise ValueError(f"unknown topic {name}; bind it with init first")
    if not target.is_dir():
        raise ValueError(f"registered wiki is currently unavailable: {target}")
    return name, target


def project_link(hub, name, target):
    if slug(name).casefold() in {"topics", "index.md", "projects.json", "wikis.json"}:
        raise ValueError(f"project name conflicts with the Wiki hub: {name}")
    link = hub / name
    if link.is_symlink():
        try:
            if link.resolve() == target:
                return link
        except (RuntimeError, OSError):
            pass
    if os.path.lexists(link):
        raise ValueError(f"project link path already in use: {link}")
    return link


def ensure_project_link(hub, name, target):
    link = project_link(hub, name, target)
    if not link.is_symlink():
        link.symlink_to(target, target_is_directory=True)


def bind_topic(hub, name, root=None, shared=False):
    name = slug(name)
    registry = read_registry(hub)
    if shared:
        if name in registry:
            raise ValueError("name already belongs to a project")
        target = checked(hub / "topics" / name)
        target.mkdir(parents=True, exist_ok=True)
        return target
    if root is None:
        current = git(Path.cwd(), "rev-parse", "--show-toplevel")
        if not current:
            raise ValueError("supply --project-root PATH, or choose --shared for cross-project knowledge")
        root = Path(current)
    root = checked(root.expanduser())
    if not root.is_dir() or root.is_relative_to(hub) or hub.is_relative_to(root):
        raise ValueError("choose an existing project directory separate from the Wiki hub")
    record = {"root": str(root), "identity": repo_identity(root)}
    previous = registry.get(name)
    moved = previous is not None and previous["root"] != str(root)
    if moved:
        old_root = Path(previous["root"])
        try:
            old_root.lstat()
        except FileNotFoundError:
            if not record["identity"] or record["identity"] != previous.get("identity"):
                raise ValueError("the previous root is missing and the repository identity differs")
        else:
            raise ValueError("name is already bound to a different project")
    if any(key != name and entry["root"] == str(root) for key, entry in registry.items()):
        raise ValueError("project root already has another name")
    if name in shared_topics(hub) and name not in registry:
        raise ValueError("shared topic with this name still exists; relocate its contents before binding")
    record["store"] = registry.get(name, {}).get("store", "wiki" if name in registry else "project-wiki")
    target = registered_store(record)
    link = hub / name
    if moved:
        index = checked(target / "INDEX.md")
        if not index.is_file():
            raise ValueError("the relocated Wiki must already have an INDEX.md")
        old_target = Path(previous["root"]) / record["store"]
        if link.is_symlink() and link.readlink() == old_target:
            with tempfile.TemporaryDirectory(dir=hub, prefix=".wiki-link-") as stage:
                draft = Path(stage) / name
                draft.symlink_to(target, target_is_directory=True)
                os.replace(draft, link)
    project_link(hub, name, target)
    target.mkdir(exist_ok=True)
    registry[name] = record
    data = {"version": 1, "projects": registry}
    atomic_write(hub / "projects.json", (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())
    return target
