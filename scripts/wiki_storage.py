"""Resolve registered project-local Wiki stores and shared hub topics."""

import contextlib
import errno
import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit

if os.name == "nt":
    import _winapi
    import msvcrt
else:
    import fcntl

WINDOWS = os.name == "nt"
HUB_NAMES = {"hub", "topics", "index.md", "projects.json", "wikis.json", "archived.json"}


def default_hub():
    return Path.home() / ".project-wiki"


def slug(value):
    if not re.fullmatch(r"[\w][\w.-]*", value, re.UNICODE) or value.endswith("."):
        raise ValueError(f"invalid topic slug: {value!r}")
    return value


def checked(path):
    absolute = Path(os.path.abspath(path))
    if WINDOWS:
        for component in (absolute, *absolute.parents):
            if component.name and (component.is_reserved() or component.name.endswith((" ", "."))
                                   or any(char in '<>:"|?*' or ord(char) < 32 for char in component.name)):
                raise ValueError(f"unsupported Windows path: {component}")
            try:
                attributes = component.lstat()
            except FileNotFoundError:
                continue
            # Reject name-surrogate reparse points, including junctions and symlinks.
            if getattr(attributes, "st_reparse_tag", 0) & 0x20000000:
                raise ValueError(f"unexpected link or junction: {component}")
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
        # Other readers may briefly prevent replacement on Windows.
        for attempt in range(21):
            try:
                os.replace(temp_path, path)
                break
            except PermissionError as error:
                if not WINDOWS or error.winerror not in (5, 32, 33) or attempt == 20:
                    raise
                time.sleep(0.05)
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
    with path.open("a+b") as file:
        if WINDOWS:
            file.seek(0)
            deadline = time.monotonic() + 60
            while True:
                try:
                    msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as error:
                    if error.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                        raise
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"timed out waiting for Wiki lock: {path}") from error
                    time.sleep(0.05)
        else:
            fcntl.flock(file, fcntl.LOCK_EX)
        yield


def locked_topic(topic):
    return lock_file(topic / ".article-writer.lock")


def read_registry(hub):
    path = checked(hub / "projects.json")
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if data.get("version") != 1 or not isinstance(data.get("projects"), dict):
        raise ValueError(f"invalid registry: {path}")
    names = set()
    for name, entry in data["projects"].items():
        slug(name)
        if WINDOWS and name.casefold() in names:
            raise ValueError(f"duplicate Windows project name: {name}")
        names.add(name.casefold())
        if isinstance(entry, dict) and entry.get("store", "wiki") not in ("wiki", "project-wiki"):
            raise ValueError(f"invalid store for {name}")
        if not isinstance(entry, dict) or not Path(entry.get("root", "")).is_absolute():
            raise ValueError(f"invalid project root for {name}")
    return data["projects"]


def shared_topics(hub):
    topics = checked(hub / "topics")
    if not topics.exists():
        return {}
    shared = {}
    for path in sorted(topics.iterdir()):
        if path.name.startswith(".") or path.is_symlink():
            continue
        if WINDOWS:
            try:
                if getattr(path.lstat(), "st_reparse_tag", 0) & 0x20000000:
                    continue
            except FileNotFoundError:
                continue
        if path.is_dir():
            shared[path.name] = path
    return shared


def registered_store(entry):
    return checked(Path(entry["root"]) / entry.get("store", "wiki"))


def git(cwd, *args):
    answer = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, encoding="utf-8", errors="surrogateescape")
    return answer.stdout.rstrip("\r\n") if not answer.returncode else ""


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
    return hashlib.sha256(token.encode("utf-8", errors="surrogateescape")).hexdigest() if token else ""


class UnregisteredProject(ValueError):
    pass


def nearest_project(matches):
    depth = max(len(path.parts) for path, _ in matches)
    nearest = [(path, name) for path, name in matches if len(path.parts) == depth]
    if len(nearest) != 1:
        raise ValueError("multiple registered projects match this checkout: " +
                         ", ".join(name for _, name in nearest))
    mapped, name = nearest[0]
    return name, checked(mapped)


def project_location(registry, cwd):
    """登録名と、現在の checkout 内でその登録に対応するルートを返す。"""
    top = git(cwd, "rev-parse", "--show-toplevel")
    # A nested independent Git repository must not inherit its parent's Wiki.
    local = [(Path(r["root"]), name) for name, r in registry.items()
             if cwd.is_relative_to(r["root"]) and (not top or Path(r["root"]).is_relative_to(top))]
    if local:
        return nearest_project(local)
    if not top:
        return None, None
    identity = repo_identity(cwd)
    common = git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
    origin = git(cwd, "remote", "get-url", "origin")
    if origin.startswith("file://"):
        local_url = urlsplit(origin)
        origin = unquote(local_url.path) if local_url.netloc in ("", "localhost") else ""
    source = Path(top) / origin if origin and "://" not in origin else None
    source_common = ""
    if source and source.is_dir():
        source_common = git(source, "rev-parse", "--path-format=absolute", "--git-common-dir")
    matches = []
    for name, record in registry.items():
        root = Path(record["root"])
        registered_common = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir") if root.is_dir() else ""
        if ((identity and identity == record.get("identity"))
                or (registered_common and registered_common in (common, source_common))
                or (registered_common and identity and identity == repo_identity(root))):
            original = git(root, "rev-parse", "--show-toplevel") if registered_common else ""
            # 同じリポジトリ内の別案件を混同しない。複製先でも相対位置を維持する。
            mapped = Path(top) / root.relative_to(original) if original else Path(top)
            if cwd.is_relative_to(mapped):
                matches.append((mapped, name))
    return nearest_project(matches) if matches else (None, None)


def match_project(registry, cwd):
    return project_location(registry, cwd)[0]


def resolve_topic(hub, name=None, cwd=None):
    hub = checked(hub)
    cwd = Path(cwd or Path.cwd()).resolve()
    registry = read_registry(hub)
    shared = shared_topics(hub)
    if not name:
        locations = [(len(p.parts), key) for key, p in shared.items() if cwd.is_relative_to(p)]
        name = max(locations)[1] if locations else match_project(registry, cwd)
        if name is None:
            raise UnregisteredProject("current directory does not identify a registered project; specify its topic")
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


def windows_junction_target(path):
    try:
        if path.lstat().st_reparse_tag != stat.IO_REPARSE_TAG_MOUNT_POINT:
            return None
        raw = str(path.readlink())
    except OSError:
        return None
    if raw.startswith('\\\\?\\UNC\\'):
        return Path('\\\\' + raw[8:])
    return Path(raw.removeprefix('\\\\?\\'))


def has_project_link(link, target):
    try:
        if WINDOWS:
            expected = windows_junction_target(link) == target
        else:
            expected = link.is_symlink()
        return expected and link.resolve(strict=True) == target
    except (OSError, RuntimeError):
        return False


def ensure_project_link(hub, name, target):
    if WINDOWS:
        link = hub / name
        create_junction = getattr(_winapi, "CreateJunction", None)
        if create_junction and name.casefold() not in HUB_NAMES and not os.path.lexists(link):
            try:
                create_junction(str(target), str(link))
            except OSError:
                pass  # The hub index can link directly to the project's file.
        return
    link = project_link(hub, name, target)
    if not link.is_symlink():
        link.symlink_to(target, target_is_directory=True)


def bind_topic(hub, name, root=None, shared=False, *, initialize=None):
    name = slug(name)
    registry = read_registry(hub)
    shared_names = shared_topics(hub)
    if WINDOWS:
        conflicts = [known for known in registry.keys() | shared_names.keys()
                     if known != name and known.casefold() == name.casefold()]
        if conflicts:
            raise ValueError(f"project name already used with different casing: {conflicts[0]}")
    if name.casefold() == "hub":
        raise ValueError("hub is reserved for the Wiki registry")
    if shared:
        if name in registry:
            raise ValueError("name already belongs to a project")
        target = checked(hub / "topics" / name)
        target.mkdir(parents=True, exist_ok=True)
        if initialize:
            initialize(target)
        return target
    if name.casefold() in HUB_NAMES:
        raise ValueError(f"project name conflicts with the Wiki hub: {name}")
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
    moved = previous is not None and Path(previous["root"]) != root
    if moved:
        old_root = Path(previous["root"])
        try:
            old_root.lstat()
        except FileNotFoundError:
            if not record["identity"] or record["identity"] != previous.get("identity"):
                raise ValueError("the previous root is missing and the repository identity differs")
        else:
            raise ValueError("name is already bound to a different project")
    if any(key != name and Path(entry["root"]) == root for key, entry in registry.items()):
        raise ValueError("project root already has another name")
    if name in shared_names and name not in registry:
        raise ValueError("shared topic with this name still exists; relocate its contents before binding")
    record["store"] = registry.get(name, {}).get("store", "wiki" if name in registry else "project-wiki")
    target = registered_store(record)
    link = hub / name
    if moved:
        index = checked(target / "INDEX.md")
        if not index.is_file():
            raise ValueError("the relocated Wiki must already have an INDEX.md")
        old_target = Path(previous["root"]) / record["store"]
    replace_link = moved and not WINDOWS and link.is_symlink() and link.readlink() == old_target
    if not WINDOWS and not replace_link:
        project_link(hub, name, target)
    target.mkdir(exist_ok=True)
    # 索引作成に失敗した登録を次回の ensure が完了済みと判定しないようにする。
    if initialize:
        initialize(target)
    if replace_link:
        with tempfile.TemporaryDirectory(dir=hub, prefix=".wiki-link-") as stage:
            draft = Path(stage) / name
            draft.symlink_to(target, target_is_directory=True)
            os.replace(draft, link)
    registry[name] = record
    data = {"version": 1, "projects": registry}
    atomic_write(hub / "projects.json", (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())
    if WINDOWS and moved and windows_junction_target(link) == old_target:
        try:
            link.rmdir()  # Remove only the known old junction, never its contents.
        except OSError:
            pass  # Keep an unremovable alias; use the direct file link instead.
    return target
