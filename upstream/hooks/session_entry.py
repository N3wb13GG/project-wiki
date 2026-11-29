#!/usr/bin/env python3
"""Serialize session-state updates across simultaneous Codex tool events."""
import runpy
from pathlib import Path

if __name__ == "__main__":
    directory = Path(__file__).resolve().parent
    setup = runpy.run_path(str(directory / "setup.py"))
    with setup["lock"](setup["LOCAL"] / ".project-wiki-session.lock"):
        runpy.run_path(str(directory / "llm_wiki_session.py"), run_name="__main__")

