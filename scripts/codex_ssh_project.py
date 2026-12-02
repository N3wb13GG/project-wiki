"""Run a named Codex project task over its registered OpenSSH connection."""

import argparse
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path, PurePosixPath


SSH_HOST = re.compile(r"remote-ssh-discovered:([A-Za-z0-9][A-Za-z0-9_.-]*)")
PROBE = b"pwd -P; git rev-parse --show-toplevel 2>/dev/null || :\n"


def select_project(inventory, label, project_id):
    rows = inventory["projects"]
    if not isinstance(rows, list):
        raise ValueError("invalid Codex project inventory")
    candidates = [row for row in rows
                  if row["projectKind"] in ("local", "remote")
                  and (row["projectId"] == project_id if project_id
                       else row["label"].casefold() == label.casefold())]
    checkouts = {(row["projectKind"], row.get("hostId"), row.get("path")): row
                 for row in candidates}
    if not checkouts:
        raise ValueError("no matching Codex checkout in the current project inventory")
    if len(checkouts) != 1:
        raise ValueError("multiple checkout locations match; ask which Codex checkout to use")
    project = next(iter(checkouts.values()))
    if project["projectKind"] != "remote":
        raise ValueError("the selected Codex checkout is local; use its local execution environment")

    match = SSH_HOST.fullmatch(project.get("hostId") or "")
    if match is None:
        raise ValueError("the selected host does not expose a verified OpenSSH connection name")
    root = project["path"]
    path = PurePosixPath(root)
    if (not path.is_absolute() or path.anchor != "/" or str(path) != root
            or ".." in path.parts or any(char in root for char in "\0\r\n")):
        raise ValueError("the selected project does not provide a canonical Linux workspace path")
    return match[1], root


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--label")
    selection.add_argument("--project-id")
    parser.add_argument("--inventory", type=Path, required=True,
                        help="JSON from the current Codex list_projects result")
    parser.add_argument("--script", type=Path,
                        help="local UTF-8 Bash script to run; omission probes the workspace")
    args = parser.parse_args()

    inventory = json.loads(args.inventory.read_text(encoding="utf-8-sig"))
    host, root = select_project(inventory, args.label, args.project_id)
    script = PROBE if args.script is None else args.script.read_text(
        encoding="utf-8-sig").encode("utf-8")
    quoted = shlex.quote(root)
    command = (f'cd {quoted} && test "$(pwd -P)" = {quoted} '
               '&& exec bash -se')
    return subprocess.run([
        "ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
        "-o", "ClearAllForwardings=yes", "--", host, command,
    ], input=script).returncode


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        sys.exit(f"project-wiki SSH routing: {exc}")
