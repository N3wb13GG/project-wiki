#!/usr/bin/env python3
"""Register ready project Wiki folders under selected Linux workspace roots."""

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path

skill_scripts = Path.home() / ".local/share/project-wiki/skill/scripts"
if not (skill_scripts / "wiki.py").is_file():
    sys.exit("Set up the service skill link with scripts/link_service_skill.py.")
sys.path.insert(0, str(skill_scripts))
import wiki
import wiki_storage as storage


SKIP_DIRECTORIES = {"node_modules", "__pycache__"}
ROOTS_CONFIG = Path("/etc/project-wiki/roots.json")


def configured_roots(config, hub):
    roots = []
    for value in json.loads(config.read_text(encoding="utf-8"))["roots"]:
        path = Path(value)
        if (not path.is_absolute() or path == Path("/") or path != storage.checked(path)
                or path.is_relative_to(hub) or hub.is_relative_to(path)):
            raise ValueError(f"invalid discovery root: {path}")
        if not path.is_dir() or path.stat().st_uid != os.getuid():
            print(f"Skipping unavailable or differently owned root: {path}", file=sys.stderr)
            continue
        roots.append(path)
    return [path for path in sorted(set(roots))
            if not any(other != path and path.is_relative_to(other) for other in roots)]


def report(error):
    print(error, file=sys.stderr)


def ready(store):
    index = store / "INDEX.md"
    return store.is_dir() and not store.is_symlink() and index.is_file() and not index.is_symlink()


def stores(work):
    for root, directories, _ in os.walk(work, onerror=report):
        path = Path(root)
        directories[:] = sorted(
            name for name in directories
            if not name.startswith(".") and name not in SKIP_DIRECTORIES
        )
        if "project-wiki" in directories:
            directories.remove("project-wiki")
            store = path / "project-wiki"
            skill_source = (store / "SKILL.md").is_file() and (store / "scripts/wiki_storage.py").is_file()
            if not store.is_symlink() and not skill_source:
                yield store


def short_name(value):
    return value.encode()[:180].decode(errors="ignore").rstrip(".-") or "project"


def available_name(hub, project, work, store, reserved):
    normalized = re.sub(r"[^\w.-]+", "-", project.name).strip(".-") or "project"
    qualified = re.sub(r"[^\w.-]+", "-", "--".join(project.relative_to(work).parts))
    normalized = short_name(normalized)
    qualified = short_name(qualified.strip(".-") or normalized)
    suffix = 1
    while True:
        if suffix == 1:
            name = normalized
        elif suffix == 2 and normalized != qualified:
            name = qualified
        else:
            name = f"{qualified}-{suffix}"
        suffix += 1
        if name.casefold() in reserved:
            continue
        try:
            storage.project_link(hub, name, store)
        except ValueError:
            continue
        return name


def index_missing_store(store):
    """Publish an initial index without replacing an index created concurrently."""
    index = store / "INDEX.md"
    if os.path.lexists(index):
        return ready(store)

    articles = []
    for root, directories, files in os.walk(store, onerror=report):
        directories[:] = sorted(
            name for name in directories
            if not name.startswith(".") and name not in SKIP_DIRECTORIES
        )
        for name in sorted(files):
            path = Path(root) / name
            if not name.startswith(".") and path.suffix.lower() == ".md" and path.is_file() and not path.is_symlink():
                articles.append(path.relative_to(store))
    if not articles:
        return False

    with tempfile.NamedTemporaryFile(dir=store, prefix=".wiki-", mode="w", encoding="utf-8") as file:
        file.write("# プロジェクト Wiki\n\n")
        for article in articles:
            label = article.with_suffix("").as_posix().replace("\n", " ").replace("\r", " ")
            file.write("- " + wiki.link(label, article.as_posix()) + "\n")
        file.flush()
        try:
            os.link(file.name, index)
        except FileExistsError:
            pass
    return ready(store)


def discover(hub, roots):
    candidates = [(root, store) for root in roots for store in stores(root)]
    failed = False
    with storage.lock_file(hub / ".registry.lock"):
        registry = storage.read_registry(hub)
        existing_roots = {Path(record["root"]) for record in registry.values()}
        reserved = {name.casefold() for name in registry.keys() | storage.shared_topics(hub).keys()}
        upstream = hub / "wikis.json"
        if upstream.exists():
            reserved.update(name.casefold() for name in json.loads(upstream.read_text())["wikis"])

        for work, store in candidates:
            project = store.parent
            if project in existing_roots:
                continue
            try:
                storage.checked(store)
                if store.stat().st_uid != os.getuid() or project.stat().st_uid != os.getuid():
                    continue
                if not index_missing_store(store):
                    continue
                name = available_name(hub, project, work, store, reserved)
                target = storage.bind_topic(hub, name, project)
                existing_roots.add(project)
                reserved.add(name.casefold())
                print(f"Registered {name}: {target}")
            except (ValueError, OSError) as error:
                report(error)
                failed = True

        for name, record in storage.read_registry(hub).items():
            try:
                target = storage.registered_store(record)
                if ready(target):
                    storage.ensure_project_link(hub, name, target)
            except (ValueError, OSError) as error:
                report(error)
                failed = True

        wiki.vault_index(hub)

    return int(failed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOTS_CONFIG)
    parser.add_argument("--hub", type=Path, default=storage.default_hub())
    args = parser.parse_args()
    os.umask(0o077)
    hub = storage.checked(args.hub.expanduser())
    if not hub.is_dir():
        parser.error("choose an existing Wiki hub")
    try:
        return discover(hub, configured_roots(args.config, hub))
    except (ValueError, KeyError, TypeError, OSError) as error:
        report(error)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
