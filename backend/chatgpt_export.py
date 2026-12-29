"""Offline adapter for explicitly authorized ChatGPT ZIP snapshots."""
import json
import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

from history import Message, Page, Scope, require_ids, scan

PART = re.compile(r"conversations(?:[-_]?([0-9]{1,6}))?\.json")
MAX_PART = 128 * 1024 * 1024
MAX_TOTAL = 512 * 1024 * 1024


def parts(archive):
    found = {}
    folders = set()
    for info in archive.infolist():
        folder, _, name = info.filename.rpartition("/")
        match = PART.fullmatch(name)
        if not match:
            continue
        if info.flag_bits & 1 or info.file_size > MAX_PART:
            raise ValueError("Unsupported or oversized conversation file")
        folders.add(folder)
        index = int(match[1]) if match[1] else -1
        if index in found:
            raise ValueError("Duplicate part")
        found[index] = info
    if len(folders) != 1 or sum(f.file_size for f in found.values()) > MAX_TOTAL:
        raise ValueError("Missing, ambiguous or oversized conversation data")
    order = sorted(found)
    if order != [-1] and (order[0] not in (0, 1) or order[-1]-order[0]+1 != len(order)):
        raise ValueError("Mixed or noncontiguous parts")
    return [found[i] for i in order]


def messages(chats):
    for message, _ in timed_messages(chats):
        yield message


def timed_messages(chats):
    if not isinstance(chats, list):
        raise ValueError("Expected conversation list")
    for chat in chats:
        if not isinstance(chat, dict) or not isinstance(chat.get("mapping"), dict):
            raise ValueError("Unsupported conversation format")
        cid = chat.get("conversation_id") or chat.get("id")
        require_ids(cid)
        for node in chat["mapping"].values():
            if not isinstance(node, dict) or "message" not in node:
                raise ValueError("Invalid conversation node")
            msg = node["message"]
            if msg is None:
                continue
            if not isinstance(msg, dict) or not isinstance(msg.get("author"), dict):
                raise ValueError("Invalid message")
            if msg["author"].get("role") != "user":
                continue
            if (msg.get("metadata") or {}).get("is_visually_hidden_from_conversation"):
                continue
            content = msg.get("content")
            if not isinstance(content, dict):
                raise ValueError("Invalid message content")
            if content.get("content_type") not in ("text", "multimodal_text"):
                continue
            if not isinstance(content.get("parts"), list):
                raise ValueError("Invalid text parts")
            body = "\n".join(p for p in content["parts"] if isinstance(p, str))
            if body.strip():
                yield Message(cid, msg.get("id"), "user", body), msg.get("create_time")


@dataclass(frozen=True)
class Snapshot:
    path: Path
    scope: Scope
    hashes: tuple[tuple[str, bytes], ...]


def inspect_snapshot(path: Path, scope: Scope, allowed) -> Snapshot:
    """Fingerprint only conversation members after local read permission."""
    require_ids(scope.account, scope.workspace)

    def check():
        if allowed(scope) is not True:
            raise PermissionError("Local read permission required")

    check()
    path = path.resolve(strict=True)
    hashes = []
    with ZipFile(path) as archive:
        for member in parts(archive):
            check()
            with archive.open(member) as stream:
                part = sha256()
                while block := stream.read(1024 * 1024):
                    check()
                    part.update(block)
                hashes.append((member.filename, part.digest()))
    check()
    return Snapshot(path, scope, tuple(hashes))


def import_snapshot(engine, snapshot: Snapshot, scope: Scope, allowed):
    """The caller's consent policy must approve this exact immutable snapshot."""
    def authorized(current):
        return current == snapshot.scope and allowed(snapshot) is True

    def pages(previous):
        with ZipFile(snapshot.path) as archive:
            members = parts(archive)
            if tuple(m.filename for m in members) != tuple(k for k, _ in snapshot.hashes):
                raise PermissionError("Archive layout changed")
            digest = sha256(b"".join(h for _, h in snapshot.hashes)).hexdigest()
            final = f"export:{digest}:end"
            for index, member in enumerate(members):
                if not authorized(scope):
                    raise PermissionError("Consent revoked")
                raw = archive.read(member)
                if sha256(raw).digest() != snapshot.hashes[index][1]:
                    raise PermissionError("Conversation snapshot changed")
                if not authorized(scope):
                    raise PermissionError("Consent revoked")
                if previous == final:
                    continue
                batch = tuple(messages(json.loads(raw.decode("utf-8-sig"))))
                last = index == len(members)-1
                cursor = final if last else f"export:{digest}:{index}"
                yield Page(scope, cursor, batch)
    return scan(engine, scope, authorized, pages)
