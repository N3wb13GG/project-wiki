"""ローカル Wiki の根拠照合、関連検索、保守と利用統計。"""

import hashlib
import json
import math
import posixpath
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import unquote

import wiki_archive
import wiki_storage as storage
from wiki_retract import CREDENTIAL, redact_input


def key(value):
    return hashlib.sha256(value.encode()).hexdigest()


def read(path):
    storage.checked(path)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def save(path, value):
    storage.atomic_write(path, json.dumps(value, ensure_ascii=False, indent=2).encode())


def state_dir(vault, name):
    return storage.checked(vault / ".insights" / storage.slug(name))


def checkout(vault, name, cwd=None):
    registry = storage.read_registry(vault)
    if name not in registry:
        return None
    matched, root = storage.project_location(registry, cwd or Path.cwd())
    return root if matched == name else Path(registry[name]["root"])


def paths(doc):
    for item in doc["evidence"]:
        source = item["source"].strip().strip("`")
        for part in re.split(r"[;；、,\n（(]|\s+と\s+", source):
            part = re.split(r":\d+|#L\d+|\s+@", part.strip(" `"))[0]
            if (
                re.fullmatch(r"[\w./@+-]+\.[a-zA-Z][\w-]*", part)
                and not part.startswith("/")
                and not set(Path(part).parts) & {"..", ".git"}
            ):
                yield part


def fingerprint(topic, root, rel):
    base = topic if rel.startswith("raw/") else root
    if (
        not base
        or Path(rel).is_absolute()
        or ".." in Path(rel).parts
        or ".git" in Path(rel).parts
    ):
        return None
    try:
        path = storage.checked(base / rel)
        if (
            not path.is_relative_to(base)
            or not path.is_file()
            or path.stat().st_size > 16000000
        ):
            return None
        with path.open("rb") as stream:
            return hashlib.sha256(stream.read()).hexdigest()
    except (ValueError, OSError):
        return None


def snapshot(vault, name, topic, doc, root, extra=None, *, observed=False):
    record_file = state_dir(vault, name) / "sources" / (key(doc["id"]) + ".json")
    previous = read(record_file)
    if (observed and previous) or (
        extra is None and previous.get("article") == doc["hash"]
    ):
        return previous
    verifying = extra is not None
    if not extra:
        extra = previous.get("extra", [])
    files = sorted(set(paths(doc)) | set(extra))
    evidence_hash = key(json.dumps(doc["evidence"], ensure_ascii=False, sort_keys=True))
    # 表題や本文の変更だけでは、確認日時や根拠ファイルの比較基準を更新しない。
    if (
        previous
        and not verifying
        and previous.get("evidence_hash", evidence_hash) == evidence_hash
        and sorted(previous["files"]) == files
    ):
        previous.update(article=doc["hash"], evidence_hash=evidence_hash)
        save(record_file, previous)
        return previous
    hashes = {p: fingerprint(topic, root, p) for p in files}
    if verifying and any(not hashes[p] for p in extra):
        raise ValueError("確認対象はルート内の読める相対ファイルに限定してください")
    record = {
        "observed_only": observed,
        "extra": extra,
        "evidence_hash": evidence_hash,
        "article": doc["hash"],
        "files": hashes,
        "checked": now(),
        "commit": storage.git(root, "rev-parse", "--verify", "HEAD") if root else "",
    }
    save(record_file, record)
    return record


def freshness(vault, name, topic, doc, root):
    record = read(state_dir(vault, name) / "sources" / (key(doc["id"]) + ".json"))
    if not record:
        return {"status": "unverified"}
    changed = [
        p for p, h in record["files"].items() if h and fingerprint(topic, root, p) != h
    ]
    if record["article"] != doc["hash"]:
        changed.append(doc["id"] + ".md")
    missing = [p for p, h in record["files"].items() if not h]
    status = (
        "changed"
        if changed
        else "unverified"
        if missing or not record["files"] or record.get("observed_only")
        else "unchanged"
    )
    return {
        "status": status,
        "changed": changed,
        "tracked_files": len(record["files"]) - len(missing),
        "observed_only": record.get("observed_only", False),
        "unresolved": missing,
        "checked": record["checked"],
        "commit": record["commit"],
    }


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# 表記揺れと、語彙が重ならない日英の概念を同じ次元に写す。
CONCEPTS = """
お気に入り ブックマーク favorite favourites bookmark starred
認証 ログイン サインイン authentication login oauth signin
権限 認可 authorization permission rls
デプロイ リリース 本番反映 公開 deploy release
不具合 障害 失敗 エラー 故障 error failure bug
復旧 復元 巻き戻し ロールバック rollback restore
高速化 遅延 速度 性能 パフォーマンス latency performance
永続化 データベース database db sql postgres supabase
検査 検証 テスト 動作確認 test lint check
配信 ストリーム stream twitch
通知 アラート notification alert
画面 表示 フロントエンド frontend ui
サーバー バックエンド backend server
削除 消去 delete remove
再開 引き継ぎ 引継ぎ resume handoff
構築 ビルド build
移行 migration
""".strip().splitlines()


def norm(text):
    return unicodedata.normalize("NFKC", text).casefold()


def features(text, groups):
    text = norm(text)
    result = Counter()
    words = re.findall(r"[a-z0-9]+|[ぁ-ヿ一-龯々]+", text)
    english = set(words)
    for word in words:
        if word.isascii():
            result[word] += 1
        else:
            for n in (2, 3):
                result.update(word[i : i + n] for i in range(len(word) - n + 1))
    for i, group in enumerate(groups):
        if any((w in english if w.isascii() else w in text) for w in group):
            result["@" + str(i)] += 4
    return result


def rank(query, corpus, groups):
    q = features(query, groups)
    rows = []
    df = Counter()
    for name, doc in corpus:
        title = " ".join([doc["title"], doc["question"], *doc["tags"], *doc["aliases"]])
        head = features(title, groups)
        body = features(doc["body"][:24000], groups)
        vec = {
            t: (3 if t in head else 1)
            * (3 if t.startswith("@") else 1)
            * (1 + math.log(min(5, head[t] + body[t])))
            for t in head.keys() | body.keys()
        }
        df.update(vec.keys())
        rows.append((name, doc, title, vec))
    scores = []
    weights = {t: 1 + math.log((len(rows) + 1) / (1 + df[t])) for t in q}
    for name, doc, title, vec in rows:
        hits = q.keys() & vec.keys()
        score = sum(weights[t] * vec[t] for t in hits) / (1 + math.log(1 + len(vec)))
        if norm(query) in norm(title):
            score += 30
        elif norm(query) in norm(doc["body"]):
            score += 10
        elif (
            not any(t.startswith("@") or t.isascii() or len(t) > 2 for t in hits)
            and len(hits) < 2
        ):
            continue
        if score:
            scores.append((round(score, 3), name, doc))
    return sorted(scores, key=lambda r: (-r[0], r[1], r[2]["id"]))


def excerpt(doc, query, groups):
    tokens = features(query, groups)
    lines = [s.strip() for s in doc["body"].splitlines() if s.strip()]
    return max(
        lines,
        key=lambda s: sum(tokens[t] for t in features(s, groups) if t in tokens),
        default="",
    )[:280]


def context(api, vault, name, topic, args):
    query = args.query.strip()
    if not query or not 1 <= args.limit <= 30:
        raise ValueError("検索語と 1～30 の件数を指定してください")
    targets = {name: topic}
    if not args.local:
        targets.update(
            {
                n: t
                for n, t in storage.shared_topics(vault).items()
                if n not in api.archived_topics(vault)
            }
        )
    corpus = [
        (n, d)
        for n, t in targets.items()
        for d in api.articles(t)
        if d["status"] == "active"
    ]
    groups = [g.split() for g in CONCEPTS]
    for n in targets:
        for group in read(state_dir(vault, n) / "concepts.json").get("groups", []):
            groups.append([norm(w) for w in group])
    for _, d in corpus:
        if d["aliases"]:
            groups.append([norm(w) for w in [d["title"], *d["aliases"]] if len(w) > 1])
    ranked = rank(query, corpus, groups)
    import wiki_vectors

    mode = "lexical"
    semantic = {}
    if corpus and not args.lexical and (wiki_vectors.MODEL / "model.onnx").exists():
        try:
            semantic = wiki_vectors.similarities(
                query, corpus, vault, cache=not args.no_metrics
            )
            mode = "hybrid"
        # ONNX の例外型は版ごとに異なるため、任意の推論処理だけを隔離する。
        except Exception as error:  # noqa: BLE001
            print("意味検索を利用できません: " + type(error).__name__, file=sys.stderr)
        if semantic:
            lexical = {(n, d["id"]): score for score, n, d in ranked}
            ranked = []
            for n, d in corpus:
                cosine = semantic[(n, d["id"])]
                score = lexical.get((n, d["id"]), 0)
                if score or cosine >= 0.45:
                    ranked.append((round(score + max(0, cosine) * 20, 3), n, d))
            ranked.sort(key=lambda r: (-r[0], r[1], r[2]["id"]))
    root = checkout(vault, name)
    results = []
    for score, n, d in ranked[: args.limit]:
        results.append(
            {
                "topic": n,
                "id": d["id"],
                "title": d["title"],
                "score": score,
                "category": d["category"],
                "excerpt": excerpt(d, query, groups),
                "files": list(dict.fromkeys(paths(d)))[:6],
                "tables": sorted(
                    set(
                        re.findall(
                            r"(?i)\b(?:from|join|update|into|table)\s+([a-z_][\w.]*)",
                            d["body"],
                        )
                    )
                )[:5],
                "cautions": [
                    line[:140]
                    for line in d["body"].splitlines()
                    if re.search("注意|禁止|落とし穴|再発防止|制約", line)
                ][:2],
                "checks": (
                    [use["purpose"] for use in d["uses"][:3]]
                    + [
                        line[:160]
                        for line in d["body"].splitlines()
                        if re.search(r"テスト|検証|pytest|npm test|cargo test", line)
                    ]
                )[:3],
                "freshness": freshness(
                    vault, n, targets[n], d, root if n == name else None
                ),
            }
        )
    output = redact_input({"mode": mode, "matches": results, "total": len(ranked)})
    if not args.no_metrics:
        track(vault, name, query, output)
    return output


def track(vault, name, query, output):
    import wiki_vectors

    rendered = json.dumps(output, ensure_ascii=False, indent=2) + "\n"
    count = wiki_vectors.count_tokens(rendered)
    folder = state_dir(vault, name)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "metrics.json"
    with storage.lock_file(folder / "metrics.lock"):
        m = read(path) or {
            "searches": 0,
            "misses": 0,
            "repeated": 0,
            "queries": {},
            "shown": {},
            "used": {},
            "output_chars": 0,
            "reported_tokens": 0,
        }
        q = key(norm(query))
        m["searches"] += 1
        m["misses"] += int(not output["matches"])
        m["repeated"] += int(q in m["queries"])
        m["queries"][q] = m["queries"].get(q, 0) + 1
        m["output_chars"] += len(rendered)
        if count is not None:
            m["output_tokens_o200k"] = m.get("output_tokens_o200k", 0) + count
            m["tokenized_searches"] = m.get("tokenized_searches", 0) + 1
        for row in output["matches"]:
            ident = row["topic"] + "/" + row["id"]
            m["shown"][ident] = m["shown"].get(ident, 0) + 1
        save(path, m)


def stats(vault, name, args):
    folder = state_dir(vault, name)
    path = folder / "metrics.json"
    if args.used or args.tokens:
        if args.tokens < 0:
            raise ValueError("トークン数は非負の整数です")
        folder.mkdir(parents=True, exist_ok=True)
        with storage.lock_file(folder / "metrics.lock"):
            m = read(path)
            if not m:
                raise ValueError("先に context を実行してください")
            for ident in args.used:
                if ident not in m["shown"]:
                    raise ValueError("表示済みの topic/記事ID を指定してください")
                m["used"][ident] = m["used"].get(ident, 0) + 1
            m["reported_tokens"] += args.tokens
            save(path, m)
    m = read(path)
    m.pop("queries", None)
    n = m.get("searches", 0)
    m["hit_rate"] = (n - m["misses"]) / n if n else None
    m["miss_rate"] = m["misses"] / n if n else None
    return m


def article_links(tokens):
    for token in tokens:
        if token["type"] == "link":
            yield token["attrs"]["url"], False
        elif token["type"] == "obsidian_link":
            yield token["attrs"]["target"], True
        elif "children" in token:
            yield from article_links(token["children"])


def source_checks(vault, name, topic, docs):
    root = checkout(vault, name)
    checks = {d["id"]: freshness(vault, name, topic, d, root) for d in docs}
    counts = Counter(v["status"] for v in checks.values())
    rate = counts["changed"] / len(checks) if checks else None
    return checks, counts, rate


def audit(api, vault, name, topic):
    import export_html

    docs = {d["id"]: d for d in api.articles(topic)}
    checks, counts, rate = source_checks(vault, name, topic, docs.values())
    targets = export_html.Targets(docs.values(), name)
    parse = export_html.mistune.create_markdown(
        renderer="ast", plugins=[export_html.obsidian_links, "table"]
    )
    inbound = Counter()
    broken, large, conflicts, similar = [], [], [], []
    claims = defaultdict(dict)
    questions = defaultdict(list)
    titles = defaultdict(list)
    for ident, d in docs.items():
        titles[norm(d["title"])].append(ident)
        questions[norm(d["question"])].append(ident)
        for line in d["body"].splitlines():
            # 明示された同じ設定キーの異なる値だけを候補にする。
            match = re.fullmatch(
                r"\s*[-*]?\s*([\w.-]+)\s*[:=：]\s*([^\s]{1,80})\s*", line
            )
            if match:
                k, v = match.groups()
                claims[norm(k)][ident] = norm(v)
        if len(d["body"]) > 8000:
            large.append(
                {
                    "id": ident,
                    "characters": len(d["body"]),
                    "sections": re.findall(r"^## (.+)$", d["body"], re.MULTILINE)[:30],
                }
            )
        for raw, is_wiki in article_links(parse(d["body"])):
            filename = unquote(raw.partition("#")[0].partition("?")[0])
            if "://" in raw or not (is_wiki or filename.endswith(".md")):
                continue
            page = targets.resolve_page(ident, filename, is_wiki)
            if page:
                if page != ident:
                    inbound[page] += 1
                continue
            if is_wiki:
                continue
            target = posixpath.normpath(
                posixpath.join(posixpath.dirname(ident), filename[:-3])
            )
            if target.startswith("wiki/") and not (topic / (target + ".md")).exists():
                broken.append([ident, target])
    for k, values in claims.items():
        if len(set(values.values())) > 1:
            conflicts.append({"field": k, "articles": sorted(values)})
    for groups in (questions, titles):
        for ids in groups.values():
            if len(ids) > 1 and ids not in similar:
                similar.append(ids)
    orphan = sorted(set(docs) - set(inbound))
    old = [
        i
        for i in orphan
        if checks[i]["status"] == "changed"
        and docs[i]["updated"]
        and (date.today() - date.fromisoformat(docs[i]["updated"])).days >= 90
    ]
    return {
        "counts": counts,
        "changed_rate": rate,
        "review": {i: v for i, v in checks.items() if v["status"] != "unchanged"},
        "duplicates": similar,
        "conflicts": conflicts,
        "orphans": orphan,
        "broken": broken,
        "split": large,
        "archive_candidates": old,
    }


def team(folder, args):
    case = storage.slug(args.case)
    path = folder / ("team-" + key(case) + ".json")
    if args.release is None and args.agent is None:
        return redact_input({"case": case, "members": read(path)})
    folder.mkdir(parents=True, exist_ok=True)
    with storage.lock_file(folder / "team.lock"):
        members = read(path)
        if args.release:
            if members.get(args.role, {}).get("id") != args.release:
                raise ValueError("登録済みの担当 ID が一致しません")
            del members[args.role]
            save(path, members)
        elif args.agent:
            if not args.scope:
                raise ValueError("対象と権限を --scope で指定してください")
            if args.role in members and members[args.role]["id"] != args.agent:
                raise ValueError("担当は登録済みです。既存担当を再利用してください")
            members[args.role] = {"id": args.agent, "scope": args.scope}
            save(path, redact_input(members))
        return redact_input({"case": case, "members": members})


def workspace(root):
    if not root:
        raise ValueError("プロジェクトのルートが必要です")
    head = storage.git(root, "rev-parse", "--verify", "HEAD")
    branch = storage.git(root, "branch", "--show-current")
    changed = storage.git(
        root, "-c", "core.quotePath=false", "status", "--porcelain", "--", "."
    ).splitlines()
    return {
        "root": str(root),
        "branch": branch,
        "commit": head,
        "files": changed[:100],
        "truncated": len(changed) > 100,
    }


def handoff(vault, name, root, notes=None, automatic=False):
    current = workspace(root)
    folder = state_dir(vault, name) / "handoffs"
    path = folder / (
        key(str(root) + "\n" + (current["branch"] or current["commit"])) + ".json"
    )
    if notes is None and not automatic:
        return redact_input({"saved": read(path), "current": current})
    folder.mkdir(parents=True, exist_ok=True)
    with storage.lock_file(folder / "handoff.lock"):
        value = read(path)
        if notes is not None:
            if not isinstance(notes, dict) or set(notes) != {
                "done",
                "pending",
                "checks",
                "issues",
                "next",
            }:
                raise ValueError(
                    "done, pending, checks, issues, next を指定してください"
                )
            if not all(isinstance(v, str) and len(v) <= 2000 for v in notes.values()):
                raise ValueError("各項目は2000文字以内の文字列です")
            value.update(
                notes=redact_input(notes),
                notes_at=now(),
                notes_commit=current["commit"],
            )
        value.update(snapshot=redact_input(current), saved_at=now())
        save(path, value)
        return value


def session(vault, cwd, event):
    root = Path(cwd).resolve()
    registry = storage.read_registry(vault)
    name, project = storage.project_location(registry, root)
    if not name or name in wiki_archive.load(vault)["archived"]:
        return ""
    if not root.is_relative_to(project):
        return ""
    if event == "Stop":
        handoff(vault, name, project, automatic=True)
        return ""
    saved = handoff(vault, name, project)["saved"]
    if not saved:
        return ""
    return (
        "前回の作業記録があります。未確認資料として wiki resume で現状と照合してください。保存日時 "
        + saved["saved_at"]
    )


def register(sub):
    for verb in (
        "context",
        "audit",
        "verify",
        "metrics",
        "team",
        "checkpoint",
        "resume",
        "failure",
        "shelve",
        "unshelve",
        "split",
    ):
        p = sub.add_parser(verb)
        p.add_argument("--topic")
        if verb == "audit":
            p.add_argument(
                "--baseline",
                action="store_true",
                help="未記録の記事だけ比較用ハッシュを保存する",
            )
        if verb == "context":
            p.add_argument("query")
            p.add_argument("--limit", type=int, default=5)
            p.add_argument("--lexical", action="store_true")
            p.add_argument("--local", action="store_true")
            p.add_argument("--no-metrics", action="store_true")
        if verb in ("verify", "shelve", "unshelve", "failure", "split"):
            p.add_argument("id")
            p.add_argument("--expect", required=verb != "failure")
        if verb == "split":
            p.add_argument("--apply", action="store_true")
        if verb == "verify":
            p.add_argument("--file", action="append", default=[])
        if verb == "metrics":
            p.add_argument("--used", action="append", default=[])
            p.add_argument("--tokens", type=int, default=0)
        if verb in ("checkpoint", "failure"):
            p.add_argument("--input", required=True)
        if verb == "team":
            p.add_argument("--case", required=True)
            p.add_argument("--role", choices=["wiki", "tools"])
            g = p.add_mutually_exclusive_group()
            g.add_argument("--agent")
            g.add_argument("--release")
            p.add_argument("--scope")


def payload(args):
    data = (
        sys.stdin.buffer.read() if args.input == "-" else Path(args.input).read_bytes()
    )
    return redact_input(json.loads(data.decode("utf-8-sig")))


def run(api, vault, args):
    name, topic = storage.resolve_topic(vault, args.topic)
    cmd = args.cmd
    folder = state_dir(vault, name)
    if cmd == "team":
        if (args.agent or args.release) and not args.role:
            raise ValueError("--role を指定してください")
        return team(folder, args)
    if cmd == "split":
        return split_article(api, vault, name, topic, args)
    if cmd == "context":
        return context(api, vault, name, topic, args)
    if cmd == "metrics":
        result = stats(vault, name, args)
        _, counts, rate = source_checks(vault, name, topic, api.articles(topic))
        result.update(freshness=counts, changed_rate=rate)
        return result
    if cmd == "audit":
        if args.baseline:
            root = checkout(vault, name)
            with storage.locked_topic(topic):
                for doc in api.articles(topic):
                    snapshot(vault, name, topic, doc, root, observed=True)
        return audit(api, vault, name, topic)
    if cmd in ("checkpoint", "resume"):
        return handoff(
            vault,
            name,
            checkout(vault, name),
            payload(args) if cmd == "checkpoint" else None,
        )
    with storage.locked_topic(topic):
        path = api.article_path(topic, args.id)
        if cmd == "failure":
            item = payload(args)
            labels = {
                "attempt": "失敗した方法",
                "cause": "原因",
                "fix": "対処",
                "prevention": "再発防止",
            }
            body = "\n\n".join(
                "## " + label + "\n\n" + api.one_line(item[k], k)
                for k, label in labels.items()
            )
            data = {
                "category": "troubleshooting",
                "title": item["title"],
                "question": item["question"],
                "evidence": item["evidence"],
                "tags": item.get("tags", []),
                "body": body,
            }
            if not args.id.startswith("wiki/troubleshooting/"):
                raise ValueError("wiki/troubleshooting/ 以下の ID が必要です")
            result = api.put(topic, args, data)
            doc = api.read_article(topic, path)[0]
            snapshot(vault, name, topic, doc, checkout(vault, name))
        else:
            archived = api.safe_path(topic, "raw", "shelved", args.id + ".md")
            source = archived if cmd == "unshelve" else path
            if api.digest(source.read_bytes()) != args.expect:
                raise ValueError("記事が変更されています")
            if cmd == "verify":
                doc = api.read_article(topic, path)[0]
                return snapshot(
                    vault, name, topic, doc, checkout(vault, name), args.file
                )
            dest = path if cmd == "unshelve" else archived
            if dest.exists():
                raise ValueError("移動先に同名の記事があります")
            dest.parent.mkdir(parents=True, exist_ok=True)
            source.rename(dest)
            result = {"id": args.id, "hash": args.expect, "action": cmd}
        api.indexes(
            topic,
            name,
            name in storage.read_registry(vault),
            obsidian_sources=(vault / ".obsidian-source-links").is_file(),
        )
        return result


def split_article(api, vault, name, topic, args):
    """元記事を目次にし、見出しごとに同じディレクトリの子記事に分ける。"""
    with storage.locked_topic(topic):
        path = api.article_path(topic, args.id)
        doc, _ = api.read_article(topic, path)
        if (
            doc["hash"] != args.expect
            or not args.id.startswith("wiki/" + doc["category"] + "/")
            or doc["category"] == "tool"
        ):
            raise ValueError("現行ハッシュと管理対象の通常記事が必要です")
        if CREDENTIAL.search(path.read_text(encoding="utf-8-sig")):
            raise ValueError("分割前に wiki retract で認証情報を確認してください")
        parts = []
        fence = None
        intro = []
        for line in doc["body"].splitlines():
            marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
            if marker and fence is None:
                fence = marker[1]
            elif (
                fence
                and line.strip().startswith(fence)
                and not line.strip().strip(fence[0])
            ):
                fence = None
            if not fence and line.startswith("## "):
                parts.append((line[3:].strip(), []))
            else:
                (parts[-1][1] if parts else intro).append(line)
        if len(parts) < 2 or fence or not doc["evidence"]:
            raise ValueError("根拠と2個以上の第2レベル見出しが必要です")
        children = {}
        for n, (title, lines) in enumerate(parts, 1):
            ident = args.id + "-part-" + str(n)
            if api.article_path(topic, ident).exists():
                raise ValueError("分割先が既に存在します")
            children[ident] = api.normalize(
                dict(
                    doc,
                    title=title,
                    question=doc["title"] + " / " + title,
                    body="\n".join(lines),
                ),
                None,
            )
            intro.append("- " + api.link(title, ident.split("/")[-1] + ".md"))
        report = {"children": list(children), "applied": args.apply}
        if not args.apply:
            return report
        backup = api.safe_path(topic, "raw", "article-history", doc["hash"] + ".md")
        original = path.read_bytes()
        if api.digest(original) != args.expect:
            raise ValueError("元記事が変更されています")
        if backup.exists() and backup.read_bytes() != original:
            raise ValueError("分割前の履歴と元記事が一致しません")
        storage.atomic_write(backup, original)
        from argparse import Namespace

        created = []
        try:
            for ident, data in children.items():
                api.put(topic, Namespace(id=ident, expect=None), data)
                created.append(api.article_path(topic, ident))
            api.put(topic, args, dict(doc, body="\n".join(intro)))
        except Exception:
            for item in created:
                item.unlink(missing_ok=True)
            raise
        api.indexes(
            topic,
            name,
            name in storage.read_registry(vault),
            obsidian_sources=(vault / ".obsidian-source-links").is_file(),
        )
        report["backup"] = str(backup.relative_to(topic))
        return report
