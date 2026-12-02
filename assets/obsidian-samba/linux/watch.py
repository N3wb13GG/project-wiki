#!/usr/bin/env python3
"""Discover project Wikis promptly when Linux workspace directories change."""

import argparse
import ctypes
import errno
import os
from pathlib import Path
import select
import struct
import subprocess
import sys
import time

from discover import ROOTS_CONFIG, SKIP_DIRECTORIES, configured_roots, storage


DISCOVER = Path(__file__).with_name("discover.py")
EVENT = struct.Struct("iIII")
CREATE = 0x100
MOVED_TO = 0x80
CLOSE_WRITE = 0x8
DELETE_SELF = 0x400
MOVE_SELF = 0x800
OVERFLOW = 0x4000
IGNORED = 0x8000
ONLY_DIRECTORY = 0x01000000
DONT_FOLLOW = 0x02000000
IS_DIRECTORY = 0x40000000
WATCH_MASK = CREATE | MOVED_TO | CLOSE_WRITE | DELETE_SELF | MOVE_SELF | ONLY_DIRECTORY | DONT_FOLLOW
QUIET_SECONDS = 0.5
LIBC = ctypes.CDLL(None, use_errno=True)


def eligible(name):
    return not name.startswith(".") and name not in SKIP_DIRECTORIES


def is_wiki(path, root):
    return "project-wiki" in path.relative_to(root).parts


def check(value):
    if value < 0:
        reason = ctypes.get_errno()
        raise OSError(reason, os.strerror(reason))
    return value


class WorkspaceWatch:
    def __init__(self, roots, config, hub):
        self.roots = roots
        self.config = config
        self.hub = hub
        self.fd = check(LIBC.inotify_init1(os.O_CLOEXEC))
        self.paths = {}

    def add_tree(self, start, workspace):
        found = False
        for root, directories, _ in os.walk(start):
            directories[:] = [name for name in directories if eligible(name)]
            current = Path(root)
            try:
                descriptor = check(LIBC.inotify_add_watch(self.fd, os.fsencode(current), WATCH_MASK))
            except OSError as error:
                if error.errno in {errno.ENOENT, errno.ENOTDIR, errno.EACCES}:
                    directories.clear()
                    continue
                raise
            self.paths[descriptor] = (current, workspace)
            found |= is_wiki(current, workspace)
        return found

    def read(self):
        changed = False
        data = os.read(self.fd, 65_536)
        offset = 0
        while offset < len(data):
            descriptor, flags, _, length = EVENT.unpack_from(data, offset)
            offset += EVENT.size
            name = os.fsdecode(data[offset:offset + length].split(b"\0", 1)[0])
            offset += length

            if flags & OVERFLOW:
                raise OverflowError("workspace inotify queue overflow")
            entry = self.paths.get(descriptor)
            if entry is None:
                continue
            current, workspace = entry
            if flags & (DELETE_SELF | MOVE_SELF | IGNORED):
                if flags & (DELETE_SELF | IGNORED) or (current and not current.is_dir()):
                    self.paths.pop(descriptor, None)
                    if flags & MOVE_SELF and not flags & IGNORED:
                        LIBC.inotify_rm_watch(self.fd, descriptor)
                continue
            if not eligible(name):
                continue
            if flags & IS_DIRECTORY and flags & (CREATE | MOVED_TO):
                added = current / name
                changed |= self.add_tree(added, workspace)
                changed |= is_wiki(added, workspace)
            elif is_wiki(current, workspace) and name.lower().endswith(".md"):
                changed = True
        return changed

    def run(self):
        for root in self.roots:
            self.add_tree(root, root)
        deadline = time.monotonic()
        print(f"Watching {len(self.paths)} workspace directories", flush=True)
        while True:
            timeout = max(0, deadline - time.monotonic()) if deadline is not None else None
            if select.select([self.fd], [], [], timeout)[0]:
                if self.read() and deadline is None:
                    deadline = time.monotonic() + QUIET_SECONDS
            if deadline is not None and time.monotonic() >= deadline:
                subprocess.run([sys.executable, "-B", str(DISCOVER), "--config", str(self.config),
                                "--hub", str(self.hub)], check=False)
                deadline = None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOTS_CONFIG)
    parser.add_argument("--hub", type=Path, default=storage.default_hub())
    args = parser.parse_args()
    while True:
        watch = WorkspaceWatch(configured_roots(args.config, args.hub), args.config, args.hub)
        try:
            watch.run()
        except OverflowError as error:
            print(error, file=sys.stderr, flush=True)
        finally:
            os.close(watch.fd)


if __name__ == "__main__":
    main()
