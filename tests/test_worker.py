"""短い待機時間を使い、実際の推論プロセスを検証する。"""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import wiki_pipe
import wiki_worker


@unittest.skipUnless(
    (Path.home() / ".local/share/project-wiki/semantic/model.onnx").is_file(),
    "ローカルモデルが必要です",
)
class WorkerTest(unittest.TestCase):
    def test_idle(self):
        self.check_idle(wiki_worker.request)

    @unittest.skipIf(
        os.name == "nt", "Windows では通常のテストが名前付きパイプを使用します"
    )
    def test_pipe_protocol(self):
        def send(texts):
            return wiki_pipe.request(
                wiki_worker.DIRECTORY,
                json.dumps(texts).encode(),
                len(texts) * 384 * 4,
                wiki_worker.IDLE_SECONDS,
            )

        self.check_idle(send)

    def check_idle(self, send):
        self.assertEqual(wiki_worker.IDLE_SECONDS, 3600)
        children = []
        spawn = subprocess.Popen

        def launch(*args, **kwargs):
            child = spawn(*args, **kwargs)
            children.append(child)
            return child

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(wiki_worker, "DIRECTORY", Path(tmp).resolve()),
            patch.object(wiki_worker, "IDLE_SECONDS", 2),
            patch.object(subprocess, "Popen", launch),
        ):
            try:
                if os.name == "nt" or send is not wiki_worker.request:
                    (Path(tmp) / wiki_pipe.STATE).write_bytes(os.urandom(32))
                first = send(["テスト"])
                time.sleep(1.25)
                self.assertEqual(first, send(["テスト"]))
                time.sleep(1.1)
                self.assertIsNone(children[0].poll())
                self.assertEqual(len(children), 1)
                self.assertEqual(children[0].wait(timeout=5), 0)
                self.assertFalse((Path(tmp) / "v1.sock").exists())
                self.assertFalse((Path(tmp) / wiki_pipe.STATE).exists())
                self.assertEqual(first, send(["テスト"]))
                self.assertEqual(len(children), 2)
                self.assertEqual(children[1].wait(timeout=5), 0)
            finally:
                for child in children:
                    if child.poll() is None:
                        child.terminate()
                        child.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
