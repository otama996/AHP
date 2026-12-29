"""Signed, app-only first use. Directory preview never registers a project."""
import os
from pathlib import Path
import stat

import companion
import fieldwork
import first_work
import global_access as hub


def entry(db, scope):
    """Return only the choices available while the local coach is off."""
    if db is None:
        return dict(version=hub.key(scope, "quick", "", "", "", ""), local=True, external=True)
    previous = db.execute("SELECT since FROM permissions WHERE scope=?", (scope,)).fetchone()
    cfg = companion.settings(db, scope)
    policy = hub.policy(db, scope)
    context = fieldwork.settings(db, scope)
    if cfg["enabled"] or first_work.current(db, scope) or fieldwork.assessing(db, scope):
        return None
    return dict(version=hub.key(scope, "quick", previous[0] if previous else "", cfg["tag"],
                                policy["tag"], context["tag"]),
                local=first_work.eligible(db, scope, ""), external=not policy["paused"])


def version(db, scope, enabled, stamp):
    if not enabled:
        info = entry(db, scope)
    else:
        info = first_work.view(db, scope, companion.settings(db, scope), stamp)
        if info and (info["phase"] != "off" or info["assessing"]):
            raise PermissionError
    if not info:
        raise PermissionError
    return info["version"]


def directory(raw):
    """Inspect only local directory metadata. Reject redirects before resolving a root."""
    if not raw or any(ord(c) < 32 or c in "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069" for c in raw):
        raise ValueError
    path = Path(raw)
    if (not path.is_absolute() or raw.startswith(("\\\\", "//")) or ".." in path.parts
            or path == Path(path.anchor)):
        raise ValueError
    if os.name == "nt":
        import ctypes
        if (len(path.drive) != 2 or path.drive[1] != ":" or not path.drive[0].isascii()
                or not path.drive[0].isalpha() or any(":" in p or p.endswith((".", " ")) for p in path.parts[1:])
                or ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 6)):
            raise ValueError
    for part in (*reversed(path.parents), path):
        info = part.lstat()
        if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError
    # A Git worktree may have a .git file instead of a directory. Never read its contents.
    for part in (path, *path.parents):
        try:
            marker = (part / ".git").lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(marker.st_mode) or getattr(marker, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError
        break
    root = hub.project_root(raw)
    if not root.name:
        raise ValueError
    return root


def resolve(db, scope, raw, tag, enabled):
    if db is not None and hub.policy(db, scope)["paused"]:
        return dict(status="paused")
    try:
        root = directory(raw)
    except (OSError, ValueError, RuntimeError):
        return dict(status="invalid")
    pid, label = hub.identity(root, scope)
    if pid == hub.project(str(first_work.ROOT), scope)[0]:
        return dict(status="local")
    if db is not None and hub.exists(db) and db.execute(
            "SELECT 1 FROM hub_projects WHERE scope=? AND project=? AND excluded=1", (scope, pid)).fetchone():
        return dict(status="excluded")
    return dict(status="ok", project=pid, root=str(root), label=label,
                plan=hub.key(scope, "trial-directory", str(int(enabled)), tag, raw, pid, str(root)))


def preview(db, scope, cmd, enabled, stamp):
    if (not cmd.nonce or cmd.task or cmd.title or cmd.criterion or cmd.rev or not cmd.value
            or cmd.plan != version(db, scope, enabled, stamp)):
        raise ValueError("Refresh the selected project")
    return resolve(db, scope, cmd.value, cmd.plan, enabled)


def start(db, scope, cmd, enabled, stamp):
    if not cmd.nonce or not cmd.plan or cmd.title or cmd.criterion or cmd.rev:
        raise ValueError("Invalid request")
    tag = version(db, scope, enabled, stamp)
    if cmd.action == "first_quick" and not enabled:
        if cmd.value != "enable-one-task-24h" or cmd.task or cmd.plan != tag:
            raise ValueError("Refresh the trial")
    elif cmd.action == ("first_directory" if enabled else "first_quick_directory"):
        result = resolve(db, scope, cmd.value, tag, enabled)
        if result["status"] != "ok" or result["project"] != cmd.task or result["plan"] != cmd.plan:
            raise ValueError("Refresh the selected project")
        db.execute(companion.DRAFTS)
        for statement in hub.DDL:
            db.execute(statement)
        if not hub.remember(db, scope, cmd.task, result["label"]):
            raise PermissionError
        # Preserve any existing sync request, pause and live setting.
        db.execute("""INSERT INTO hub_policy VALUES(?,?,0,0,0)
                      ON CONFLICT(scope) DO UPDATE SET tag=excluded.tag""", (scope, hub.uid()))
    else:
        raise PermissionError
    if not first_work.eligible(db, scope, cmd.task):
        raise PermissionError
    if not enabled:
        db.execute("""INSERT INTO permissions(scope,enabled,since) VALUES(?,1,?)
                      ON CONFLICT(scope) DO UPDATE SET enabled=1,since=excluded.since""", (scope, stamp))
    first_work.start(db, scope, cmd.task, stamp)
