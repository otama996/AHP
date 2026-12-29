"""Single-process dashboard tasks. No provider is installed in the local app."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
from threading import Event, Lock

from sqlalchemy import select

from analysis_engine import Source
from analysis_queue import enqueue, jobs, run
from history import Scope, revisions


def snapshot(engine):
    r = revisions.c
    latest = {}
    with engine.connect() as conn:
        for row in conn.execute(select(revisions).order_by(
                r.conversation, r.message, r.revision.desc())):
            key = Scope(row.account, row.workspace), row.conversation, row.message
            if key in latest:
                continue
            if not row.body.strip() or sha256(row.body.encode()).hexdigest() != row.digest:
                raise ValueError("Invalid message")
            latest[key] = Source(row.conversation, row.message, row.revision, row.body)
    scopes = {key[0] for key in latest}
    if len(scopes) != 1:
        raise ValueError("Expected one scope")
    return scopes.pop(), tuple(latest.values())


class Workflow:
    def __init__(self, engine, fixture=None):
        self.engine = engine
        self.fixture = fixture
        self.lock = Lock()
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.stop = Event()
        self.state = dict(status="idle" if fixture else "disabled", steps=0, stage="", job="")

    def close(self):
        self.stop.set()
        self.pool.shutdown()

    def command(self, action):
        with self.lock:
            busy = self.state["status"] in ("running", "cancelling")
            if action == "start" and self.fixture and not busy:
                expected, invoke = self.fixture
                if snapshot(self.engine) != expected:
                    raise ValueError("Unexpected input")
                scope, sources = expected
                job = enqueue(self.engine, sources, scope=scope)
                self.stop.clear()
                self.committed = False
                self.state = dict(status="running", steps=0, stage="", job=job)
                self.pool.submit(self.execute, job, sources, invoke)
            elif busy and action == "cancel/"+self.state["job"]:
                if self.committed:
                    return self.state.copy()
                self.stop.set()
                self.state["status"] = "cancelling"
            elif action not in ("status", "start"):
                raise ValueError("Stale task")
            return self.state.copy()

    def execute(self, job, sources, invoke):
        @contextmanager
        def commit_guard():
            with self.lock:
                if self.stop.is_set():
                    raise PermissionError()
                yield
                self.committed = True

        def step(stage, rows, allowed):
            with self.lock:
                self.state["stage"] = stage
            if not allowed():
                raise PermissionError()
            return invoke(stage, rows, allowed)

        def progress(count):
            with self.lock:
                self.state["steps"] = count

        status = "failed"
        try:
            result = run(self.engine, job, sources, lambda _: not self.stop.is_set(),
                         invoke=step, progress=progress, commit_guard=commit_guard)
            status = "completed" if result.findings else "insufficient"
        except PermissionError:
            status = "revoked"
        except Exception:
            # Keep input and provider exceptions out of responses and logs.
            status = "failed"
        finally:
            with self.lock:
                self.state["status"] = status
            if status == "revoked":
                with self.engine.begin() as conn:
                    conn.execute(jobs.update().where(jobs.c.id == job,
                        jobs.c.status == "queued").values(status="revoked"))

