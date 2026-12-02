#!/usr/bin/env python3
"""Use opted-in Docker bind mounts to register Wikis on the Linux host."""

import argparse
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import time
from urllib.parse import urlsplit

import wiki
import wiki_storage as storage


ENABLED = "org.project-wiki.enabled"
PROJECT = "org.project-wiki.path"
PROTECTED = tuple(Path(path) for path in ("/boot", "/dev", "/etc", "/proc", "/root", "/run",
                                           "/sys", "/usr", "/var/cache", "/var/lib", "/var/log",
                                           "/var/spool", "/srv/project-wiki-view"))


def docker_command(arguments, env=None):
    result = subprocess.run(["docker", *arguments], env=env, capture_output=True, text=True,
                            check=False, timeout=10)
    if result.returncode:
        raise ValueError(f"Docker could not run {' '.join(arguments[:2])}")
    return result.stdout.strip()


class LocalDocker:
    def __init__(self):
        context = os.environ.get("DOCKER_CONTEXT")
        endpoint = os.environ.get("DOCKER_HOST")
        if context or not endpoint:
            context = context or docker_command(["context", "show"])
            endpoint = docker_command(["context", "inspect", "--format",
                                       "{{.Endpoints.docker.Host}}", "--", context])
        url = urlsplit(endpoint)
        if (url.scheme != "unix" or url.netloc or url.query or url.fragment
                or not Path(url.path).is_absolute() or not Path(url.path).is_socket()):
            raise ValueError("use a Docker Unix socket on the Linux host that owns the bind source")
        self.endpoint = endpoint
        self.env = os.environ.copy()
        self.env.pop("DOCKER_CONTEXT", None)
        identity = self.command("info", "--format", "{{.OSType}}|{{.OperatingSystem}}|{{.KernelVersion}}")
        operating, product, kernel = identity.split("|", 2)
        if operating != "linux" or "docker desktop" in product.casefold() or kernel != os.uname().release:
            raise ValueError("the Docker Engine must run on this Linux host, outside Docker Desktop")

    def command(self, *arguments):
        return docker_command(["--host", self.endpoint, *arguments], self.env)

    def containers(self):
        return self.command("container", "ls", "--quiet", "--filter", f"label={ENABLED}=true").splitlines()

    def inspect(self, identifier):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", identifier):
            raise ValueError("invalid Docker container name or ID")
        return json.loads(self.command("container", "inspect", "--", identifier))[0]


def container_path(value):
    path = PurePosixPath(value)
    if not path.is_absolute() or ".." in path.parts or str(path) != value or path == PurePosixPath("/"):
        raise ValueError("specify a normalized absolute container project directory")
    return path


def bind_root(container, requested, hub):
    config = container["Config"]
    labels = config.get("Labels") or {}
    project = container_path(requested or labels.get(PROJECT) or config.get("WorkingDir") or "/")
    locations = [(PurePosixPath(mount["Destination"]), mount) for mount in container["Mounts"]]
    containing = [(destination, mount) for destination, mount in locations if project.is_relative_to(destination)]
    if not containing:
        raise ValueError("project is in the container layer; migrate it to a host bind first")
    destination, mount = max(containing, key=lambda match: len(match[0].parts))
    if mount.get("Type") != "bind":
        raise ValueError(f"project uses a {mount.get('Type', 'non-bind')} mount; migrate to a host bind first")
    if not mount.get("RW"):
        raise ValueError("the project bind mount must be writable")
    if any(other != project and other.is_relative_to(project) for other, _ in locations):
        raise ValueError("a nested Docker mount shadows part of this project or Wiki")
    source = Path(mount["Source"])
    candidate = source.joinpath(*project.relative_to(destination).parts)
    if not source.is_absolute() or candidate == Path("/") or any(
            candidate.is_relative_to(folder) or folder.is_relative_to(candidate)
            for folder in (*PROTECTED, hub)):
        raise ValueError("the host project path overlaps the Wiki hub or a protected system location")
    root = storage.checked(candidate)
    if not root.is_dir() or root.stat().st_uid != os.getuid() or not os.access(root, os.R_OK | os.W_OK | os.X_OK):
        raise ValueError("the host project must be an accessible directory owned by this Linux account")
    if any(part.startswith(".") for part in root.parts[1:]):
        raise ValueError("the host project path contains a hidden directory")
    top = storage.git(root, "rev-parse", "--show-toplevel")
    if top and Path(top).resolve() != root:
        raise ValueError("container directory maps to a Git subdirectory; use the project root")
    return project, root


def file_state(path):
    if not path.is_file():
        return None
    info = path.stat()
    return info.st_dev, info.st_ino, info.st_mtime_ns, info.st_size


def available_topic(hub, root, registry):
    base = re.sub(r"[^\w.-]+", "-", root.name).strip(".-")
    base = base.encode()[:160].decode(errors="ignore").rstrip(".-") or "project"
    names = {"hub", "_project-files"}
    names.update(name.casefold() for name in registry.keys() | storage.shared_topics(hub).keys())
    upstream = hub / "wikis.json"
    if upstream.exists():
        names.update(name.casefold() for name in json.loads(upstream.read_text())["wikis"])
    counter = 1
    while True:
        name = base if counter == 1 else f"{base}-{counter}"
        counter += 1
        if name.casefold() in names or os.path.lexists(hub / name):
            continue
        try:
            storage.project_link(hub, name, root / "project-wiki")
            return name
        except ValueError:
            continue


def synchronize(hub, root, previous_state):
    store = storage.checked(root / "project-wiki")
    index = storage.checked(store / "INDEX.md")
    if not index.is_file():
        return None, None
    if (store.stat().st_uid != os.getuid() or index.stat().st_uid != os.getuid()
            or not os.access(store, os.R_OK | os.W_OK | os.X_OK) or not os.access(index, os.R_OK)):
        raise ValueError("the container Wiki must be readable and owned by the host account")
    files = storage.checked(store / "FILES.md")
    hub.mkdir(mode=0o700, parents=True, exist_ok=True)
    source_links = (hub / ".obsidian-source-links").is_file()
    with storage.lock_file(hub / ".registry.lock"):
        registry = storage.read_registry(hub)
        matches = [name for name, record in registry.items() if Path(record["root"]) == root]
        if len(matches) > 1:
            raise ValueError("multiple host Wiki registrations match this project")
        if matches:
            name = matches[0]
            if storage.registered_store(registry[name]) != store:
                raise ValueError("the existing host registry uses a different Wiki store")
        else:
            name = available_topic(hub, root, registry)
            storage.bind_topic(hub, name, root)
        storage.ensure_project_link(hub, name, store)
        storage.init_obsidian(hub)
        (hub / "topics").mkdir(exist_ok=True)
        state = (name, source_links, file_state(files))
        if previous_state != state and source_links:
            with storage.locked_topic(store):
                wiki.project_inventory.refresh(store, name, obsidian_sources=True)
                state = (name, source_links, file_state(files))
        if not matches:
            wiki.vault_index(hub)
    return name, state


def follow(engine, hub, once):
    states = {}
    messages = {}
    while True:
        current = set(engine.containers())
        for identifier in sorted(current):
            try:
                container = engine.inspect(identifier)
                config = container["Config"]
                if (config.get("Labels") or {}).get(ENABLED) != "true":
                    continue
                _, root = bind_root(container, None, hub)
                name, states[identifier] = synchronize(hub, root, states.get(identifier))
                message = f"{name}: {root}" if name else f"Waiting for a Wiki index: {root}"
            except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as error:
                message = str(error)
            if messages.get(identifier) != message:
                print(f"{identifier}: {message}", flush=True)
            messages[identifier] = message
        states = {identifier: state for identifier, state in states.items() if identifier in current}
        messages = {identifier: message for identifier, message in messages.items() if identifier in current}
        if once:
            return
        time.sleep(2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vault", type=Path, default=storage.default_hub())
    operations = parser.add_subparsers(dest="operation", required=True)
    inspect = operations.add_parser("inspect", help="show the checked host bind path without registering")
    inspect.add_argument("container")
    inspect.add_argument("--container-path")
    watcher = operations.add_parser("follow", help="register opted-in running containers")
    watcher.add_argument("--once", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    if os.getuid() == 0:
        parser.error("run as the unprivileged host Wiki owner")
    try:
        hub = storage.checked(args.vault.expanduser())
        engine = LocalDocker()
        if args.operation == "inspect":
            project, root = bind_root(engine.inspect(args.container), args.container_path, hub)
            print(json.dumps({"container_project": str(project), "host_project": str(root)}, ensure_ascii=False))
        else:
            follow(engine, hub, args.once)
    except KeyboardInterrupt:
        return
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
