"""Check Git content without reading the local database, runtime files or credentials."""
import re
import subprocess
import sys

from baseline import private, ROOT


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def staged():
    for row in git("ls-files", "--stage", "-z").split(b"\0"):
        if row:
            info, path = row.split(b"\t", 1)
            yield info.split()[1].decode(), path.decode()


def history():
    for row in git("rev-list", "--objects", "--all", "--filter=object:type=blob").splitlines():
        oid, _, path = row.partition(b" ")
        if path:
            yield oid.decode(), path.decode()


def scan(entries):
    paths = set()
    blobs = set()
    for oid, path in entries:
        paths.add(path)
        blobs.add(oid)
    if any(private(path) for path in paths):
        raise ValueError("Private file pattern in Git. Inspect names locally before distribution.")
    # Batch reads avoid a subprocess per blob on Windows. Do not print matching text.
    pattern = re.compile(rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----\s+[A-Za-z0-9+/]{16,}"
                         rb"|\b(?:sk-(?:proj-)?|gh[pousr]_|github_pat_)[A-Za-z0-9_-]{24,}"
                         rb"|[A-Za-z]:[/\\]Users[/\\][0-9]{4,}[/\\]",re.I)
    checked = 0
    with subprocess.Popen(["git","cat-file","--batch"], cwd=ROOT, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as proc:
        for oid in blobs:
            proc.stdin.write((oid+"\n").encode())
            proc.stdin.flush()
            header = proc.stdout.readline().split()
            if len(header)!=3 or int(header[2])>8*1024*1024:
                raise ValueError("Unresolved or large object. Review manually.")
            data = proc.stdout.read(int(header[2]))
            if proc.stdout.read(1)!=b"\n":
                raise ValueError("Unable to inspect object")
            if header[1]!=b"blob":
                continue
            checked+=1
            if data.startswith(b"SQLite format 3\0") or pattern.search(data):
                raise ValueError("Review suspected private content locally in object "+oid[:12])
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError("git cat-file failed")
    print(f"Checked {checked} blobs. Review screenshots, prose and history separately.")


if __name__=="__main__":
    if sys.argv[1:] not in ([],["--history"]):
        raise SystemExit("usage: release_check.py [--history]")
    scan(staged())
    if len(sys.argv)>1:
        scan(history())
