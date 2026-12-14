"""多言語 MiniLM のローカル CPU 推論。記事本文や検索文を外部に送らない。"""

import hashlib
import sys
from pathlib import Path

import wiki_storage as storage

MODEL = Path.home() / ".local/share/project-wiki/semantic"


def load_encoder():
    sys.path.insert(0, str(MODEL / "lib"))
    try:
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer
    finally:
        sys.path.pop(0)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    model = ort.InferenceSession(
        str(MODEL / "model.onnx"),
        sess_options=options,
        providers=["CPUExecutionProvider"],
    )
    tokenizer = Tokenizer.from_file(str(MODEL / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=128)
    tokenizer.enable_padding(pad_id=1, pad_token="<pad>")

    def encode(texts):
        batch = tokenizer.encode_batch(texts)
        ids = np.asarray([x.ids for x in batch], dtype=np.int64)
        mask = np.asarray([x.attention_mask for x in batch], dtype=np.int64)
        hidden = model.run(
            None,
            {
                "input_ids": ids,
                "attention_mask": mask,
                "token_type_ids": np.zeros_like(ids),
            },
        )[0]
        pooled = (hidden * mask[:, :, None]).sum(axis=1)
        return (
            pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-8)
        ).astype("float32")

    return encode


def similarities(query, corpus, vault, cache=True):
    import wiki_worker

    sys.path.insert(0, str(MODEL / "lib"))
    try:
        import numpy as np
    finally:
        sys.path.pop(0)

    local = None

    def encode(texts):
        nonlocal local
        if local is None:
            try:
                data = wiki_worker.request(texts)
                return np.frombuffer(data, dtype="float32").reshape(len(texts), 384)
            except (OSError, ValueError, RuntimeError):
                local = load_encoder()
        return local(texts)

    vector = encode([query])[0]
    missing = []
    scores = {}
    for name, doc in corpus:
        ident = (name, doc["id"])
        text = (
            doc["title"]
            + "。"
            + doc["question"]
            + "。"
            + " ".join(doc["tags"])
            + "。"
            + doc["body"][:500]
        )
        digest = hashlib.sha256(text.encode()).hexdigest()
        path = storage.checked(
            vault / ".insights" / name / "minilm-v1" / (digest + ".bin")
        )
        if path.is_file() and path.stat().st_size == vector.nbytes:
            scores[ident] = float(
                np.frombuffer(path.read_bytes(), dtype="float32") @ vector
            )
        else:
            missing.append((ident, path, text))
    for start in range(0, len(missing), 8):
        batch = missing[start : start + 8]
        vectors = encode([text for _, _, text in batch])
        for (ident, path, _), embedding in zip(batch, vectors):
            if cache:
                storage.atomic_write(path, embedding.tobytes())
            scores[ident] = float(embedding @ vector)
    return scores


def count_tokens(text):
    """o200k_base のローカル辞書が存在するときだけ計測する。"""
    import os

    directory = MODEL / "encodings"
    url = "https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken"
    path = directory / hashlib.sha1(url.encode()).hexdigest()
    if (
        not path.is_file()
        or hashlib.sha256(path.read_bytes()).hexdigest()
        != "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d"
    ):
        return None
    sys.path.insert(0, str(MODEL / "lib"))
    original = os.environ.get("TIKTOKEN_CACHE_DIR")
    try:
        os.environ["TIKTOKEN_CACHE_DIR"] = str(directory)
        import tiktoken

        return len(tiktoken.get_encoding("o200k_base").encode_ordinary(text))
    except (ImportError, OSError, ValueError):
        return None
    finally:
        sys.path.pop(0)
        if original is None:
            del os.environ["TIKTOKEN_CACHE_DIR"]
        else:
            os.environ["TIKTOKEN_CACHE_DIR"] = original
