"""Windows の MiniLM 用。認証したローカル名前付きパイプでバイト列だけを渡す。"""

import hashlib
import json
import os
import queue
import secrets
import subprocess
import sys
import threading
import time
from multiprocessing import AuthenticationError
from multiprocessing.connection import Client, Listener
from pathlib import Path

import wiki_storage as storage

STATE = "pipe-v1.key"


def address(folder, key):
    name = "wiki-" + hashlib.sha256(key).hexdigest()[:32]
    if os.name == "nt":
        return "\\\\.\\pipe\\" + name
    # 同じ通信処理を Unix の一時ディレクトリでもテストできる。
    return str(folder / name)


def start(folder, idle, state):
    flags = (
        {"creationflags": subprocess.CREATE_NO_WINDOW}
        if os.name == "nt"
        else {"start_new_session": True}
    )
    proc = subprocess.Popen(
        [sys.executable, "-B", "-E", "-s", str(Path(__file__).resolve()), str(idle)],
        cwd=folder,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        **flags,
    )
    deadline = time.monotonic() + 15
    while not state.exists():
        if proc.poll() is not None or time.monotonic() >= deadline:
            raise OSError("MiniLM の起動を確認できません")
        time.sleep(0.05)


def request(folder, payload, expected, idle):
    state = storage.checked(folder / STATE)
    try:
        with storage.lock_file(folder / "start.lock"):
            for attempt in range(2):
                if not state.exists():
                    start(folder, idle, state)
                key = state.read_bytes()
                try:
                    if len(key) != 32:
                        raise OSError("無効なキーです")
                    conn = Client(address(folder, key), authkey=key)
                    break
                except (AuthenticationError, EOFError, OSError):
                    if attempt:
                        raise
                    state.unlink(missing_ok=True)
        with conn:
            conn.send_bytes(payload)
            if not conn.poll(60):
                raise TimeoutError("MiniLM が応答しません")
            result = conn.recv_bytes(expected)
            if len(result) != expected:
                raise OSError("推論結果のサイズが一致しません")
            return result
    except (AuthenticationError, EOFError) as exc:
        raise OSError("MiniLM との接続が切れました") from exc


def accept_connections(listener, pending):
    # Windows の Listener.accept は待ち時間を指定できないため別スレッドで待つ。
    while True:
        try:
            pending.put(listener.accept())
        except (AuthenticationError, EOFError):
            continue
        except OSError:
            return


def serve(folder, idle):
    from wiki_vectors import load_encoder
    from wiki_worker import LIMIT

    state = storage.checked(folder / STATE)
    key = secrets.token_bytes(32)
    pending = queue.Queue(maxsize=16)
    with Listener(address(folder, key), authkey=key) as listener:
        storage.atomic_write(state, key)
        try:
            threading.Thread(
                target=accept_connections, args=(listener, pending), daemon=True
            ).start()
            encode = load_encoder()
            deadline = time.monotonic() + idle
            while True:
                try:
                    conn = pending.get(timeout=max(0, deadline - time.monotonic()))
                except queue.Empty:
                    break
                with conn:
                    try:
                        if not conn.poll(10):
                            continue
                        texts = json.loads(conn.recv_bytes(LIMIT))
                        if not isinstance(texts, list) or not 1 <= len(texts) <= 8:
                            continue
                        if not all(isinstance(t, str) for t in texts):
                            continue
                        conn.send_bytes(encode(texts).tobytes())
                        deadline = time.monotonic() + idle
                    except (ValueError, OSError, EOFError):
                        continue
        finally:
            with storage.lock_file(folder / "start.lock"):
                if state.exists() and state.read_bytes() == key:
                    state.unlink()


if __name__ == "__main__":
    serve(Path.cwd(), float(sys.argv[1]))
