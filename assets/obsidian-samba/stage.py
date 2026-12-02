#!/usr/bin/env python3
"""Render the Obsidian/Samba integration into a new staging directory."""

import argparse
from ipaddress import IPv4Network
import json
import os
from pathlib import Path
import pwd
import re
import shutil


ASSETS = Path(__file__).resolve().parent


def write_template(source, dest, values, *, wsl=False):
    content = source.read_text(encoding="utf-8")
    for key, value in values.items():
        content = content.replace(f"@{key}@", value)
    if wsl:
        content = content.replace("Before=smb.service\n", "")
    dest.write_text(content, encoding="utf-8")


def path_allowed(candidate, hub, uid):
    candidate = candidate.expanduser()
    path = Path(os.path.abspath(candidate))
    view = Path("/srv/project-wiki-view")
    forbidden = re.compile(r'[%\\"\x00-\x1f\x7f]')
    if (not candidate.is_absolute() or candidate != path or path.resolve() != path
            or forbidden.search(str(path)) or path == Path("/")
            or path.is_relative_to(hub) or hub.is_relative_to(path)
            or path.is_relative_to(view) or view.is_relative_to(path)
            or not path.is_dir() or path.stat().st_uid != uid):
        raise ValueError(f"use a separate, existing account-owned path with no symlinks: {candidate}")
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account", required=True, help="existing Linux Wiki account")
    parser.add_argument("--wsl", action="store_true", help="generate the local Windows/WSL view without Samba")
    parser.add_argument("--interface", help="Samba LAN interface")
    parser.add_argument("--lan", type=IPv4Network, help="permitted LAN CIDR")
    parser.add_argument("--root", action="append", type=Path,
                        help="optional scan root for unregistered Wiki folders; repeat to scan independent trees")
    parser.add_argument("--list-registered", action="store_true",
                        help="print the registry paths for review without staging")
    parser.add_argument("directory", nargs="?", type=Path, help="new staging directory")
    args = parser.parse_args()

    try:
        account = pwd.getpwnam(args.account)
    except KeyError:
        parser.error("unknown local Linux account")
    if account.pw_uid == 0 or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*", args.account):
        parser.error("choose a regular, unprivileged account")
    home = Path(account.pw_dir)
    if not re.fullmatch(r"/[A-Za-z0-9_./-]+", str(home)) or home.resolve() != home:
        parser.error("the account home must be a real absolute path without spaces")
    hub = home / ".project-wiki"
    if args.list_registered:
        if args.directory is not None:
            parser.error("--list-registered takes no staging directory")
        try:
            contents = (hub / "projects.json").read_text(encoding="utf-8")
        except OSError as error:
            parser.error(str(error))
        print(contents.rstrip())
        return
    if args.directory is None:
        parser.error("provide a new staging directory")
    if args.wsl and (args.interface is not None or args.lan is not None):
        parser.error("--wsl does not take Samba LAN settings")
    if not args.wsl and (args.interface is None or args.lan is None):
        parser.error("provide --interface and --lan for Samba")
    requested_roots = args.root or []
    try:
        roots = {path_allowed(value, hub, account.pw_uid) for value in requested_roots}
    except (ValueError, OSError) as error:
        parser.error(str(error))
    roots = sorted(path for path in roots
                   if not any(other != path and path.is_relative_to(other) for other in roots))
    if not args.wsl and (args.interface == "lo" or not re.fullmatch(r"[A-Za-z0-9_.-]+", args.interface)):
        parser.error("specify the LAN interface name")
    if not args.wsl and args.lan.prefixlen == 0:
        parser.error("choose the actual LAN subnet")

    output = args.directory.expanduser()
    if output.exists() or output.is_symlink():
        parser.error("the staging directory must be new")
    values = {"USER": args.account, "HOME": str(home), "INTERFACE": args.interface or "",
              "LAN": str(args.lan),
              "ROOTS": " ".join(f'"-{path}"' for path in roots)}
    output.mkdir()
    for folder in ("systemd", "linux", "obsidian"):
        (output / folder).mkdir()
    for template in (ASSETS / "systemd").glob("project-wiki-*"):
        write_template(template, output / "systemd" / template.name, values, wsl=args.wsl)
    if not args.wsl:
        template = ASSETS / "samba" / "smb.conf.example"
        (output / "samba").mkdir()
        write_template(template, output / "samba" / template.name, values)
    for folder in ("linux", "obsidian"):
        for asset in (ASSETS / folder).iterdir():
            shutil.copy2(asset, output / folder / asset.name)
    config = {"roots": [str(path) for path in roots]}
    (output / "linux" / "roots.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    catalog = ASSETS.parent.parent / "scripts" / "obsidian_catalog.py"
    shutil.copy2(catalog, output / "linux" / catalog.name)
    print(output.resolve())


if __name__ == "__main__":
    main()
