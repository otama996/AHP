"""Read-only release check. Never export text, keys or source identifiers."""
import sqlite3
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def private(path):
    p = Path(str(path).lower().replace("\\","/"))
    # Public, project-scoped report skill. Keep installed skills and local config private.
    if p.as_posix()==".agents/skills/ahp-report/skill.md":
        return False
    return bool(set(p.parts) & {"data", "dist", "node_modules", ".venv", "__pycache__", ".codex", ".agents"}
                or p.name.startswith((".env","ahp-monthly-","ahp-weekly-"))
                or p.name=="chat.html" or p.match("conversations*.json")
                or ".db" in p.name or ".sqlite" in p.name
                or p.suffix in {".bin", ".pem", ".zip", ".pdf", ".key", ".pfx", ".jsonl"})


def verify(path):
    with sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True) as db:
        if db.execute("PRAGMA quick_check").fetchall()!=[("ok",)]:
            raise ValueError("Integrity failure")
        if db.execute("SELECT version FROM schema_version").fetchall()!=[(1,)]:
            raise ValueError("Unsupported baseline")
        memory = sqlite3.connect(":memory:")
        try:
            db.backup(memory)
            if memory.execute("PRAGMA integrity_check").fetchall()!=[("ok",)]:
                raise ValueError("Snapshot failed")
        finally:
            memory.close()
    db.close()


if __name__=="__main__":
    tracked = subprocess.check_output(["git","ls-files","-z"], cwd=ROOT).decode().split("\0")
    if any(private(p) for p in tracked if p):
        raise SystemExit("Private material staged")
    verify(ROOT/"data"/"ahp.db")
    from export_review import export
    for source in ("ChatGPT","Codex","AHP"):
        report = export(source)["items"][0]
        print(source,len(report["dimensions"]),"dimensions",
              sum(len(m["evidence"]) for m in report["dimensions"].values()),"references")
    print("Index, live read-only database and in-memory recovery OK")
