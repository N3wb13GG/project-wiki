"""同一ユーザーの検索間で MiniLM を共有する。ファイルの読み書きは呼び出し側で行う。"""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import wiki_storage as storage

IDLE_SECONDS = 60 * 60
DIRECTORY = Path.home() / ".cache/project-wiki-minilm"
LIMIT = 2 * 1024 * 1024


def request(texts):
    payload = json.dumps(texts, ensure_ascii=False).encode()
    if len(payload) > LIMIT:
        raise ValueError("バッチの上限を超えました")
    folder = storage.checked(DIRECTORY)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name == "nt":
        import wiki_pipe

        return wiki_pipe.request(folder, payload, len(texts) * 384 * 4, IDLE_SECONDS)
    info = folder.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise OSError("専用ディレクトリの権限を確認してください")
    path = folder / "v1.sock"
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(60)
        with storage.lock_file(folder / "start.lock"):
            try:
                client.connect(str(path))
            except (FileNotFoundError, ConnectionRefusedError):
                path.unlink(missing_ok=True)
                with socket.socket(socket.AF_UNIX) as listener:
                    listener.bind(str(path))
                    listener.listen(32)
                    fd = listener.fileno()
                    subprocess.Popen(
                        [
                            sys.executable,
                            "-B",
                            "-E",
                            "-s",
                            str(Path(__file__).resolve()),
                            str(fd),
                            str(IDLE_SECONDS),
                        ],
                        pass_fds=(fd,),
                        start_new_session=True,
                        cwd=folder,
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    client.connect(str(path))
        client.sendall(payload)
        client.shutdown(socket.SHUT_WR)
        expected = len(texts) * 384 * 4
        with client.makefile("rb") as stream:
            result = stream.read(expected + 1)
        if len(result) != expected:
            raise OSError("推論結果のサイズが一致しません")
        return result


def serve(listener, idle):
    from wiki_vectors import load_encoder

    path = Path(listener.getsockname())
    inode = path.stat().st_ino
    try:
        encode = load_encoder()
        deadline = time.monotonic() + idle
        while time.monotonic() < deadline:
            listener.settimeout(max(0.001, deadline - time.monotonic()))
            try:
                connection, _ = listener.accept()
            except socket.timeout:
                break
            with connection:
                connection.settimeout(10)
                try:
                    with connection.makefile("rb") as stream:
                        raw = stream.read(LIMIT + 1)
                    if len(raw) > LIMIT:
                        continue
                    texts = json.loads(raw)
                    if not isinstance(texts, list) or not 1 <= len(texts) <= 8:
                        continue
                    if not all(isinstance(t, str) for t in texts):
                        continue
                    connection.sendall(encode(texts).tobytes())
                    deadline = time.monotonic() + idle
                except (OSError, ValueError):
                    continue
    finally:
        listener.close()
        with storage.lock_file(path.parent / "start.lock"):
            if path.exists() and path.stat().st_ino == inode:
                path.unlink()


if __name__ == "__main__":
    serve(socket.socket(fileno=int(sys.argv[1])), float(sys.argv[2]))
