"""Legacy report schema and validation for history and test fixtures. No model client."""
import json
import re
from dataclasses import dataclass
from typing import Literal

from dimensions import DIMENSIONS
from behavior import Mark
from pydantic import BaseModel, ConfigDict, Field

MODEL = "historical-fixture"
VERSION = "m5.0"
BUDGET = 24000


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Preference(Strict):
    side: Literal["E","I","S","N","T","F","J","P"]
    reason: str = Field(min_length=3, max_length=100, pattern=r"\S")


class Citation(Strict):
    id: str
    quote: str = Field(min_length=1, max_length=160)
    domains: list[str] = Field(default_factory=list, max_length=2)
    mark: Mark | None = None
    preference: Preference | None = None


class Finding(Strict):
    dimension: Literal["认知行为", "情绪与沟通", "知识结构", "金融素养", "逻辑表现", "人格与心理"]
    indicator: str
    direction: Literal["支持", "反例"]
    observation: str = Field(min_length=1, max_length=400)
    evidence: list[Citation] = Field(min_length=1, max_length=3)


class Result(Strict):
    findings: list[Finding] = Field(max_length=12)


@dataclass(frozen=True)
class Source:
    conversation: str
    message: str
    revision: int
    text: str


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def size(value):
    return len(encode(value).encode())


def batches(rows):
    batch = []
    used = 2
    for row in rows:
        length = size(row) + 1
        if length + 2 > BUDGET:
            raise ValueError("Input exceeds batch budget")
        if used + length > BUDGET:
            yield batch
            batch, used = [], 2
        batch.append(row)
        used += length
    if batch:
        yield batch


PRIVATE = re.compile(r"(?i)https?://\S+|[\w.+-]{1,128}@[\w.-]+|(?:sk-|bearer\s+)[\w.-]+|(?:\+?\d[ -]?){7,}")


def prepare(sources):
    """Opaque IDs and source offsets stay stable for an ordered snapshot."""
    lookup, groups = {}, {}
    for i, src in enumerate(sources):
        if not src.text.strip():
            raise ValueError("Empty source")
        masked = PRIVATE.sub(lambda m: "█" * len(m[0]), src.text)
        for offset in range(0, len(masked), 3000):
            key = f"m{i}_{offset}"
            lookup[key] = (src, offset)
            groups.setdefault(src.conversation, []).append(
                {"id": key, "text": masked[offset:offset+3000]})
    return lookup, [batch for group in groups.values() for batch in batches(group)]


def mark_id(data):
    if not data:
        return None
    return data["context"], data["action"], tuple(data["facts"])


def validate(stage, rows, result):
    if stage == "conversation":
        inputs = {r["id"]: r["text"] for r in rows}
    else:
        permitted = {(r["dimension"], r["indicator"], r["direction"], c["id"], c["quote"],
                      tuple(c.get("domains", [])),mark_id(c.get("mark")),encode(c.get("preference")))
                     for r in rows for c in r["evidence"]}
    for finding in result.findings:
        if finding.indicator not in DIMENSIONS[finding.dimension].indicators:
            raise ValueError("Unknown indicator for dimension")
        if not finding.observation.strip():
            raise ValueError("Empty finding")
        for c in finding.evidence:
            if c.domains and (finding.dimension != "知识结构" or len(set(c.domains)) != len(c.domains)
                              or any(not re.fullmatch(r"[\w·-]{1,16}", t) for t in c.domains)):
                raise ValueError("Invalid domains")
            if not c.quote.strip() or "█" in c.quote:
                raise ValueError("Invalid quote")
            if stage == "conversation":
                if c.quote not in inputs.get(c.id, ""):
                    raise ValueError("Unverified citation")
            elif (finding.dimension, finding.indicator, finding.direction, c.id, c.quote,
                  tuple(c.domains), mark_id(c.model_dump()["mark"]), encode(c.model_dump()["preference"])) not in permitted:
                raise ValueError("Citation changed")
    return result
