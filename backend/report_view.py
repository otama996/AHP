"""Read-only projection for the local unpacked dashboard."""
import hmac
import json
import re
import time
from pathlib import Path
from threading import Lock

from sqlalchemy import select

from analysis_queue import jobs, reports, origins
from dimensions import DIMENSIONS
from strength import enrich
from behavior import assess
from portrait import synthesize


class ViewProof:
    def __init__(self, path: Path):
        self.path = path
        self.used = {}
        self.lock = Lock()

    def accept(self, proof, action="reports"):
        if not re.fullmatch(r"[0-9]{10}\.[a-f0-9]{32}\.[a-f0-9]{64}", proof):
            return False
        message, signature = proof.rsplit(".", 1)
        now = int(time.time())
        issued = int(message[:10])
        if abs(now-issued) > 30:
            return False
        try:
            key = self.path.read_bytes()
        except OSError:
            return False
        expected = hmac.digest(key, (action+":"+message).encode(), "sha256").hex()
        if len(key) != 32 or not hmac.compare_digest(expected, signature):
            return False
        with self.lock:
            self.used = {k:v for k,v in self.used.items() if v >= now}
            if message in self.used:
                return False
            self.used[message] = issued + 30
        return True


def read_reports(conn, labels=None, annotations=None, *, verify=None):
    query = (select(reports, jobs.c.model, jobs.c.version, jobs.c.snapshot, origins.c.scope)
             .join(jobs, jobs.c.id == reports.c.job)
             .join(origins, origins.c.job == reports.c.job)
             .where(jobs.c.status.in_(("completed", "insufficient")))
             .order_by(reports.c.created.desc(), reports.c.job.desc()))
    latest = conn.execute(query.limit(1)).first()
    if latest is None:
        return []
    matching = query.where(origins.c.scope == latest.scope,
                           reports.c.rubric == latest.rubric,
                           jobs.c.version == latest.version, jobs.c.model == latest.model)
    output = []
    for row in conn.execute(matching.limit(1 if verify else 20)):
        dims = json.loads(row.dimensions)
        aliases = {}
        def alias(identity):
            return aliases.setdefault(identity, len(aliases)+1)

        for name in DIMENSIONS:
            for e in dims[name]["evidence"]:
                if verify:
                    verify(row.snapshot, e)
                conversation = e.pop("conversation")
                e["chat"] = alias(("chat",conversation))
                e["item"] = alias(("item",conversation,e.pop("message")))
                digest = e.pop("digest")
                if labels and name == "知识结构" and not e.get("domains"):
                    e["domains"] = labels.get(digest, [])
        profile = json.loads(row.profile)
        for finding in profile:
            for citation in finding["evidence"]:
                citation.pop("id")
        report = enrich(dict(created=row.created.isoformat()+"Z", model=row.model,
                           version=row.version,rubric=row.rubric,
                           dimensions=dims,profile=profile))
        output.append(synthesize(assess(report, annotations)))
    return output
