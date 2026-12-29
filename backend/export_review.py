"""Read-only packaging input. Prints private data only into the builder's pipe."""
import json
import sqlite3
import sys
from sqlalchemy import create_engine
from dimensions import DIMENSIONS
from report_view import read_reports
from local_review import CODEX, DATA, labels, annotations, read_codex


def quiz_view(joint):
    """Only fixed question text and inferred directions. Never ship evidence with a quiz."""
    prefs = joint["preferences"]
    axes = [{k:a[k] for k in ("pair","lead","name","terms")} for a in prefs["axes"]]
    return dict(source="Quiz",questions=joint["questions"],
                preferences=dict(axes=axes,pattern=prefs["pattern"]))


def export(source):
    if source in ("ChatGPT", "AHP", "Quiz"):
        db = create_engine("sqlite://", creator=lambda: sqlite3.connect(
            (DATA / "ahp.db").as_uri()+"?mode=ro", uri=True))
        if source in ("AHP", "Quiz"):
            from unified import read_joint
            rows = [read_joint(db)]
        else:
            with db.connect() as conn:
                rows = read_reports(conn, labels(), annotations("ChatGPT"))
        db.dispose()
    elif source == "Codex":
        rows = [read_codex(CODEX)]
    else:
        raise ValueError("Unknown source")
    if not rows:
        raise ValueError("No saved review")
    if source == "Quiz":
        return quiz_view(rows[0]["joint"])
    return dict(dimensions={name:d.indicators for name,d in DIMENSIONS.items()},
                items=rows, source=source)


if __name__ == "__main__":
    if sys.stdout.isatty():
        raise SystemExit("Use the offline report builder")
    print(json.dumps(export(sys.argv[1]), ensure_ascii=True))

