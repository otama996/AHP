from baseline import private, verify
import sqlite3
import pytest


def test_index_boundary():
    assert not private("backend/main.py")
    assert not private(".agents/skills/ahp-report/SKILL.md")
    assert private(".agents/skills/ahp-report/local.json")
    assert private(".agents/skills/ahp-coach/SKILL.md")
    assert all(private(p) for p in ["data/quiz.html","extension/dist/local-view.bin",
                                     ".env.local","private.sqlite","x.db-wal","cache/old.SQLITE3-wal",
                                     "Conversations-001.json","AHP-monthly-2026-02-01.md","run.jsonl",
                                     ".codex/hooks.json",r"backup\Data\example.txt"])


def test_copy_and_reject_future_version(tmp_path):
    path=tmp_path/"original.db"
    with sqlite3.connect(path) as db:
        db.executescript("CREATE TABLE schema_version(version); INSERT INTO schema_version VALUES(1);")
        before=path.read_bytes()
        verify(path)
        assert path.read_bytes()==before
        db.execute("UPDATE schema_version SET version=9")
        db.commit()
        with pytest.raises(ValueError):
            verify(path)
