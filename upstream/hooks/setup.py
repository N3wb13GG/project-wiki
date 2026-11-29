#!/usr/bin/env python3
"""Inspect lifecycle hooks and remember this machine's explicit setup choice."""
import argparse
import contextlib
import hashlib
import json
import os
import platform
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

EVENTS = ("SessionStart", "UserPromptSubmit", "PostToolUse", "PreCompact", "PostCompact", "Stop")
LOCAL = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser().resolve()
HERE = Path(__file__).resolve().parent
MACHINE = hashlib.sha256((sys.platform + ":" + platform.node()).encode()).hexdigest()[:16]
CHOICE = LOCAL / "project-wiki" / ("setup-" + MACHINE + ".json")
MANIFEST = LOCAL / "hooks.json"


def read_json(path, default):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else default


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as f:
        temp = Path(f.name)
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.write("\n")
    try:
        if path.exists():
            os.chmod(temp, path.stat().st_mode & 0o777)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


@contextlib.contextmanager
def lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        if os.name == "nt":
            import msvcrt
            if stream.seek(0, 2) == 0:
                stream.write(b"0")
                stream.flush()
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def codex_binary():
    candidates = [shutil.which("codex.exe" if os.name == "nt" else "codex"),
                  Path.home() / ".local/bin/codex"]
    if os.name == "nt":
        candidates += [shutil.which("codex.cmd")]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return str(candidate)
    raise ValueError("Codex CLI not found; inspect the active client's /hooks before installing.")


def discovered():
    # Read the live union of user, TOML, managed and plugin hook sources.
    p = subprocess.Popen([codex_binary(), "app-server", "--listen", "stdio://"],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         text=True, encoding="utf-8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    timer = threading.Timer(18, p.kill)
    timer.start()
    def rpc(method, params, rid=None):
        msg = {"method": method, "params": params}
        if rid is not None:
            msg["id"] = rid
        p.stdin.write(json.dumps(msg) + "\n")
        p.stdin.flush()
        if rid is not None:
            for line in p.stdout:
                row = json.loads(line)
                if row.get("id") == rid:
                    if "error" in row:
                        raise ValueError("Codex hooks discovery failed: " + str(row["error"]))
                    return row["result"]
            raise ValueError("Codex did not return hook discovery results")
    try:
        result = rpc("initialize", {"clientInfo": {"name": "wiki-setup", "version": "1"},
                     "capabilities": {"experimentalApi": True}}, 1)
        if Path(result["codexHome"]).resolve() != LOCAL:
            raise ValueError("The Codex server is using a different CODEX_HOME")
        rpc("initialized", {})
        sites = rpc("hooks/list", {"cwds": [str(Path.home())]}, 2)["data"]
        if len(sites) != 1 or sites[0].get("errors") or sites[0].get("warnings"):
            raise ValueError("Codex returned incomplete hook discovery: " +
                             str([(s.get("errors"), s.get("warnings")) for s in sites]))
        return sites[0]["hooks"]
    finally:
        timer.cancel()
        p.terminate()
        p.wait(timeout=5)
        p.stdin.close()
        p.stdout.close()


def expected(event):
    args = [sys.executable, "-I", str(HERE / "session_entry.py"), "hook", "--harness",
            "codex", "--event-name", event, "--if-enabled"]
    if os.name == "nt":
        # Include an outer command for the Windows host, even when paths contain spaces.
        if any("%" in value for value in (args[0], args[2])):
            raise ValueError("A literal percent sign in a Windows executable path cannot be safely registered.")
        return 'cmd.exe /d /v:off /s /c ""' + args[0] + '" -I "' + args[2] + '" ' + " ".join(args[3:]) + '"' 
    return shlex.join(args)


def registration(row, event):
    cmd = row.get("command") or ""
    plugin = row.get("pluginId") == "wiki@llm-wiki"
    markers = ("llm_wiki_session.py", "llm-wiki-session", "llm-wiki-hook.cmd",
               "project-wiki/upstream/hooks/session_entry.py", "development-wiki/upstream/hooks/session_entry.py")
    if not plugin and cmd != expected(event) and not any(x in cmd.replace("\\", "/") for x in markers):
        return None
    if row.get("source") not in ("user", "system", "managed", "plugin") or not event:
        return "unexpected_scope_or_event"
    if ("--event-name " + event) not in cmd or "--if-enabled" not in cmd:
        return "unrecognized_command"
    if plugin:
        # An existing upstream plugin counts only when it records into this vault.
        config_root = Path.home() / ".config"
        def hub(config_name, fallback):
            config = read_json(config_root / config_name / "config.json", {})
            return Path(config.get("hub_path") or config.get("resolved_path") or fallback).expanduser().resolve()
        if hub("llm-wiki", "~/wiki") != hub("project-wiki", "~/.project-wiki"):
            return "plugin_uses_different_hub"
        source = Path(row.get("sourcePath") or "")
        if not (source.is_file() and (source.parent / "llm_wiki_session.py").is_file()):
            return "missing_plugin_handler"
        if os.name == "nt" and "llm-wiki-hook.cmd" in cmd and not (source.parent / "llm-wiki-hook.cmd").is_file():
            return "missing_plugin_launcher"
    elif cmd == expected(event):
        if not (HERE / "session_entry.py").is_file() or not (HERE / "llm_wiki_session.py").is_file():
            return "missing_handler"
    elif os.name == "posix":
        args = shlex.split(cmd)
        target = next((Path(x) for x in args if x.endswith(("/llm_wiki_session.py", "/session_entry.py"))), None)
        if target is None or not target.is_absolute() or not target.is_file():
            return "missing_or_unverified_handler"
        tail = ["hook", "--harness", "codex", "--event-name", event, "--if-enabled"]
        index = args.index(str(target))
        prefix = args[:index]
        if prefix[:1] == ["/usr/bin/flock"] and len(prefix) == 3:
            prefix = prefix[2:]
        if prefix[-1:] == ["-I"]:
            prefix = prefix[:-1]
        if len(prefix) != 1 or args[index+1:] != tail or not os.access(prefix[0], os.X_OK):
            return "missing_or_unrecognized_interpreter"
        if not (target.parent / "llm_wiki_session.py").is_file():
            return "missing_handler"
        if target.name == "session_entry.py" and not (target.parent / "setup.py").is_file():
            return "missing_setup_helper"
    else:
        return "unverified_handler_path"
    if row.get("enabled") is not True:
        return "disabled"
    if row.get("trustStatus") != "trusted":
        return "requires_trust"
    return "active"


def inspect():
    events = {e: [] for e in EVENTS}
    for row in discovered():
        event = next((e for e in EVENTS if e.lower() == row["eventName"].lower()), None)
        if event:
            state = registration(row, event)
            if state:
                events[event].append(state)
    # A disabled hook feature or unloaded file may be absent from hooks/list.
    # Never append a second command to an event whose existing definition was not loaded.
    disk = read_json(MANIFEST, {}).get("hooks", {})
    for e in EVENTS:
        for group in disk.get(e, []):
            for h in group.get("hooks", []):
                cmd = str(h.get("commandWindows") if os.name == "nt" and "commandWindows" in h else h.get("command", ""))
                if (not events[e] and
                    (cmd == expected(e) or any(marker in cmd for marker in ("llm_wiki_session.py", "llm-wiki-session", "llm-wiki-hook.cmd", "session_entry.py")))):
                    events[e].append("defined_but_not_loaded")
    missing = [e for e, states in events.items() if not states]
    issues = {e: states for e, states in events.items() if len(states) > 1 or
              any(s not in ("active", "requires_trust", "disabled") for s in states)}
    states = [s for details in events.values() for s in details]
    if issues:
        status = "repair_required"
    elif not states:
        status = "unconfigured"
    elif missing:
        status = "partial"
    elif "disabled" in states:
        status = "disabled"
    elif "requires_trust" in states:
        status = "review_trust"
    else:
        status = "ready"
    hub_config = read_json(Path.home()/".config/project-wiki/config.json", {})
    hub = Path(hub_config.get("hub_path") or hub_config.get("resolved_path") or "~/.project-wiki").expanduser()
    capture = read_json(hub/".sessions/config.json", {}).get("enabled", True)
    if status == "ready" and capture is False:
        status = "capture_disabled"
    return {"status": status, "missing": missing, "events": events, "capture_enabled": capture}


def install(missing):
    if not all((HERE / file).is_file() for file in ("session_entry.py", "llm_wiki_session.py")):
        raise ValueError("Install the complete project-wiki skill before configuring hooks.")
    original = MANIFEST.read_bytes() if MANIFEST.exists() else None
    doc = json.loads(original.decode("utf-8-sig")) if original is not None else {"hooks": {}}
    hooks = doc.setdefault("hooks", {})
    for e in missing:
        command = expected(e)
        handler = {"type": "command", "command": command, "timeout": 10,
                   "statusMessage": "Wiki session: " + e}
        if os.name == "nt":
            handler["commandWindows"] = command
        group = {"hooks": [handler]}
        if e in ("PostToolUse", "PreCompact", "PostCompact"):
            group["matcher"] = "*"
        hooks.setdefault(e, []).append(group)
    if (MANIFEST.read_bytes() if MANIFEST.exists() else None) != original:
        raise ValueError("hooks.json changed during setup; retry after rechecking.")
    save(MANIFEST, doc)


def act(command):
    previous = LOCAL / "development-wiki" / CHOICE.name
    choice = read_json(CHOICE if CHOICE.exists() else previous, {}).get("choice")
    if command == "decline":
        save(CHOICE, {"choice": "declined"})
        return {"status": "declined", "choice": "declined"}
    if command == "allow":
        save(CHOICE, {"choice": "allowed"})
        choice = "allowed"
    result = inspect()
    if command in ("allow", "retry") and choice == "allowed" and result["status"] in ("partial", "unconfigured"):
        install(result["missing"])
        result = inspect()
    if result["status"] in ("unconfigured", "partial"):
        if choice is None and command == "prompt":
            save(CHOICE, {"choice": "pending"})
            choice = "pending"
            result["action"] = "ask"
        elif choice == "pending":
            result["action"] = "pending"
        elif choice == "declined":
            result["action"] = "declined"
        elif choice == "allowed":
            result["action"] = "retry"
        else:
            result["action"] = "offer"
    result["choice"] = choice
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("status", "prompt", "allow", "decline", "retry"))
    args = parser.parse_args()
    try:
        with (contextlib.nullcontext() if args.command == "status" else lock(CHOICE.with_suffix(".lock"))):
            result = act(args.command)
        print(json.dumps(result, ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as err:
        print(json.dumps({"status": "unavailable", "detail": str(err)}, ensure_ascii=False))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

