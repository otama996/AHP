"""Single-worker durable analysis queue. Only job metadata and validated results persist."""
from contextlib import nullcontext
from dataclasses import asdict
from datetime import datetime, timezone
from hashlib import sha256
from uuid import uuid4

from scoring import RUBRIC, score
from sqlalchemy import DateTime, func, Column, Integer, MetaData, String, Table, Text, select

from analysis_engine import MODEL, VERSION, Result, batches, encode, prepare, validate

metadata = MetaData()
origins = Table("analysis_origin", metadata,
                Column("job", String, primary_key=True),
                Column("scope", String, nullable=False))
jobs = Table("analysis_job", metadata,
             Column("id", String, primary_key=True),
             Column("snapshot", String, nullable=False),
             Column("status", String, nullable=False),
             Column("model", String, nullable=False),
             Column("version", String, nullable=False),
             Column("evidence", Text))
steps = Table("analysis_step", metadata,
              Column("job", String, primary_key=True),
              Column("seq", Integer, primary_key=True),
              Column("stage", String, nullable=False),
              Column("fingerprint", String, nullable=False),
              Column("result", Text, nullable=False))


reports = Table("analysis_report", metadata,
                Column("job", String, primary_key=True),
                Column("rubric", String, primary_key=True),
                Column("created", DateTime, server_default=func.now(), nullable=False),
                Column("dimensions", Text, nullable=False),
                Column("profile", Text, nullable=False))


def digest(value):
    return sha256(encode(value).encode()).hexdigest()


def enqueue(engine, sources, *, scope=None):
    sources = tuple(sources)
    if not sources or len({(s.conversation, s.message) for s in sources}) != len(sources):
        raise ValueError("Expected unique messages in one scope")
    job = uuid4().hex
    with engine.begin() as conn:
        if scope is not None:
            conn.execute(origins.insert().values(job=job, scope=digest(asdict(scope))))
        conn.execute(jobs.insert().values(id=job, status="queued", model=MODEL,
                     version=VERSION, snapshot=digest([asdict(s) for s in sources])))
    return job


def recover_interrupted(engine):
    """Run only at exclusive worker startup, before processing any jobs."""
    with engine.begin() as conn:
        return conn.execute(jobs.update().where(
            jobs.c.status == "running").values(status="failed")).rowcount


def run(engine, job, sources, allowed, *, invoke, progress=None, commit_guard=nullcontext):
    """Execute a queued job or resume its validated steps with the same snapshot."""
    def permitted():
        return allowed(job) is True

    def check():
        if not permitted():
            raise PermissionError("Analysis not authorized")

    check()
    sources = tuple(sources)
    snapshot = digest([asdict(s) for s in sources])
    with engine.begin() as conn:
        changed = conn.execute(jobs.update().where(
            jobs.c.id == job, jobs.c.snapshot == snapshot,
            jobs.c.model == MODEL, jobs.c.version == VERSION,
            jobs.c.status.in_(("queued", "failed", "revoked"))
        ).values(status="running"))
        if changed.rowcount != 1:
            raise ValueError("Invalid job, state or snapshot")
    seq = 0

    def step(stage, rows):
        nonlocal seq
        check()
        seq += 1
        fingerprint = digest([stage, rows])
        with engine.connect() as conn:
            cached = conn.execute(select(steps).filter_by(job=job, seq=seq)).first()
        if cached:
            if cached.fingerprint != fingerprint:
                raise ValueError("Checkpoint mismatch")
            output = Result.model_validate_json(cached.result)
        else:
            output = invoke(stage, rows, permitted)
        check()
        output = validate(stage, rows, Result.model_validate(output))
        if not cached:
            with engine.begin() as conn:
                conn.execute(steps.insert().values(job=job, seq=seq, stage=stage,
                             fingerprint=fingerprint, result=output.model_dump_json()))
        if progress:
            progress(seq)
        return output.model_dump()["findings"]

    try:
        lookup, groups = prepare(sources)
        findings = []
        for group in groups:
            findings.extend(step("conversation", group))
        dimensions = score(findings, lookup)
        for _ in range(8):
            if not findings:
                break
            reduced = []
            for group in batches(findings):
                reduced.extend(step("aggregate", group))
            findings = reduced
            if len(list(batches(findings))) <= 1:
                break
        else:
            raise ValueError("Aggregation exceeded budget")
        final = step("profile", findings) if findings else []
        evidence = []
        for index, finding in enumerate(final):
            for ref in finding["evidence"]:
                src, offset = lookup[ref["id"]]
                start = src.text.index(ref["quote"], offset)
                evidence.append(dict(finding=index, conversation=src.conversation,
                                     message=src.message, revision=src.revision,
                                     start=start, end=start+len(ref["quote"])))
        check()
        with commit_guard(), engine.begin() as conn:
            conn.execute(reports.insert().values(job=job, rubric=RUBRIC,
                         created=datetime.now(timezone.utc).replace(tzinfo=None),
                         dimensions=encode(dimensions), profile=encode(final)))
            check()
            conn.execute(jobs.update().where(jobs.c.id == job).values(
                status="completed" if final else "insufficient", evidence=encode(evidence)))
        return Result.model_validate({"findings":final})
    except Exception as exc:
        with engine.begin() as conn:
            conn.execute(jobs.update().where(jobs.c.id == job).values(
                status="revoked" if isinstance(exc, PermissionError) else "failed"))
        raise


