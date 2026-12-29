"""Explicit one-shot import. No HTTP endpoint, network client or scheduler."""
import argparse
import json
import os
import sqlite3
from collections import Counter
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from storage_paths import writable_root

ROOT = Path(__file__).resolve().parents[1]


def local_sources():
    """Only use configured locations with both Codex indexes present."""
    candidates = [Path.home() / ".codex"]
    if home := os.getenv("CODEX_HOME"):
        candidates.insert(0, Path(home))
    legacy = writable_root(ROOT) / "data/codex-history.txt"
    if legacy.is_file():
        candidates.append(Path(legacy.read_text(encoding="utf-8-sig").strip()))
    return list(dict.fromkeys(p.resolve() for p in candidates if p.is_absolute()
                              and (p / "state_5.sqlite").is_file()
                              and (p / "thread_history_1.sqlite").is_file()))

DDL = """
CREATE TABLE IF NOT EXISTS codex_user_revision (
    thread_id TEXT NOT NULL,
    item_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    created_ms INTEGER NOT NULL,
    digest TEXT NOT NULL,
    body TEXT NOT NULL,
    kind TEXT NOT NULL,
    source_mask INTEGER NOT NULL,
    origin TEXT NOT NULL,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(thread_id, item_id, revision)
)
"""

QUERY = """
SELECT i.thread_id, i.item_id, i.created_at_ms, t.source,
       (SELECT json_group_array(json_extract(part.value,'$.text'))
          FROM json_each(i.item_json,'$.content') part
         WHERE json_extract(part.value,'$.type')='text')
FROM thread_items i LEFT JOIN catalog.threads t ON t.id=i.thread_id
WHERE i.item_type='userMessage'
"""


def extract(parts):
    if not parts or not all(isinstance(x, str) for x in parts):
        return None
    text = "\n".join(parts)
    clean = text.strip()
    start = "<send_user_message_question_reply>"
    end = "</send_user_message_question_reply>"
    if clean.startswith(start) and clean.endswith(end):
        try:
            replies = json.loads(clean[len(start):-len(end)])
        except ValueError:
            return None
        if not isinstance(replies, list) or not replies or not all(
            isinstance(r, dict) and isinstance(r.get("answer"), str)
            and r["answer"].strip() for r in replies
        ):
            return None
        return "answer", "\n".join(r["answer"] for r in replies)
    if not clean or clean.startswith(("<", "# AGENTS.md instructions")) or any(
        marker in text for marker in ("<codex_internal_context", "<environment_context>",
                                      "<send_user_message_question_reply>", "<turn_aborted>")
    ):
        return None
    return "text", text


def readonly(path):
    return path.resolve(strict=True).as_uri() + "?mode=ro"


def collect(roots):
    counts = Counter()
    rows = {}
    for index, root in enumerate(roots):
        with closing(sqlite3.connect(readonly(root / "thread_history_1.sqlite"),
                                     uri=True, timeout=5)) as src:
            src.execute("ATTACH DATABASE ? AS catalog", (readonly(root / "state_5.sqlite"),))
            src.execute("PRAGMA query_only=ON")
            src.execute("PRAGMA trusted_schema=OFF")
            for thread, item, created, origin, raw in src.execute(QUERY):
                counts["source_rows"] += 1
                if origin not in ("vscode", None):
                    counts["noninteractive_rows"] += 1
                    continue
                result = extract(json.loads(raw))
                if result is None:
                    counts["unrecognized_rows"] += 1
                    continue
                if not thread or not item or not isinstance(created, int):
                    raise ValueError("Invalid message identity")
                kind, body = result
                key = (thread, item)
                digest = sha256(body.encode()).hexdigest()
                mask = 1 << index
                if key in rows:
                    old = rows[key]
                    if old[1] != digest or old[3] != kind:
                        raise ValueError("Source copies disagree on user text")
                    counts["overlap"] += 1
                    mask |= old[4]
                    origin = origin or old[5]
                rows[key] = (created, digest, body, kind, mask, origin or "unknown")
    counts["unique"] = len(rows)
    counts["threads"] = len({thread for thread, _ in rows})
    counts["missing_catalog"] = sum(row[5] == "unknown" for row in rows.values())
    counts["answers"] = sum(row[3] == "answer" for row in rows.values())
    return counts, rows


def import_once(roots, target, *, authorized=False):
    if authorized is not True:
        raise PermissionError("Explicit local import consent required")
    target = target.resolve(strict=True)
    if any(target.samefile(root / name) for root in roots
           for name in ("thread_history_1.sqlite", "state_5.sqlite")):
        raise ValueError("Invalid target")
    counts, rows = collect(roots)
    with closing(sqlite3.connect(target.as_uri() + "?mode=rw", uri=True)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT version FROM schema_version").fetchall() != [(1,)]:
            raise ValueError("Unsupported AHP database")
        db.execute(DDL)
        counts["inserted"] = 0
        for key, row in rows.items():
            latest = db.execute(
                "SELECT revision,digest FROM codex_user_revision "
                "WHERE thread_id=? AND item_id=? ORDER BY revision DESC LIMIT 1", key
            ).fetchone()
            if latest and latest[1] == row[1]:
                db.execute("UPDATE codex_user_revision SET source_mask=source_mask | ?, "
                           "origin=CASE WHEN origin='unknown' THEN ? ELSE origin END "
                           "WHERE thread_id=? AND item_id=? AND revision=?",
                           (row[4], row[5], *key, latest[0]))
                continue
            db.execute("INSERT INTO codex_user_revision "
                       "(thread_id,item_id,revision,created_ms,digest,body,kind,source_mask,origin) "
                       "VALUES (?,?,?,?,?,?,?,?,?)",
                       (*key, latest[0]+1 if latest else 1, *row))
            counts["inserted"] += 1
    return dict(counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--import-once", action="store_true", required=True)
    args = parser.parse_args()
    sources = local_sources()
    if not sources:
        parser.error("No complete local Codex indexes found")
    stats = import_once(sources, writable_root(ROOT) / "data/ahp.db", authorized=args.import_once)
    print(json.dumps(stats))
