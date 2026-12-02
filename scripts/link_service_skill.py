#!/usr/bin/env python3
"""Link the installed skill to the location used by its Linux services."""

import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    skill = Path(__file__).resolve().parents[1]
    if not (skill / "SKILL.md").is_file() or not (skill / "scripts/wiki.py").is_file():
        parser.exit(1, "Run this helper from the installed project-wiki folder.\n")
    target = Path.home() / ".local/share/project-wiki/skill"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            target.symlink_to(skill, target_is_directory=True)
        except FileExistsError:
            if not target.is_symlink() or target.resolve() != skill:
                parser.exit(1, f"Existing service path was left in place: {target}\n")
    except (OSError, RuntimeError) as exc:
        parser.exit(1, f"Cannot link the service skill: {exc}\n")
    print(target)


if __name__ == "__main__":
    main()
