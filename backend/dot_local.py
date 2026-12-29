"""Scoped Dot desktop trial. No remote forwarding, account or real coach access."""
import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import socket
import sys
import threading
import time

import uvicorn

from dot_mcp import transport
from dot_trial import MAX_SECONDS, Trial

NAME = "ahp-paper-boat"
TEMPLATE = Path(__file__).resolve().parents[1] / "integrations" / NAME


@contextmanager
def temporary_skill(parent, port, until):
    dest = parent / NAME
    # Refuse collisions even if this optional integration was not packaged.
    # mkdir(exist_ok=False) below still protects against races.
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(dest)
    client = dest / "scripts" / "lookup.ps1"
    content = (TEMPLATE / "scripts" / "lookup.ps1").read_text(encoding="utf-8")
    content = content.replace("__PORT__", str(port)).replace("__UNTIL__", str(until))
    guide = (TEMPLATE / "SKILL.md").read_text(encoding="utf-8")
    guide = guide.replace("__CLIENT__", str(client).replace("'", "''"))
    dest.mkdir(parents=True, exist_ok=False)
    files = {}
    try:
        client.parent.mkdir()
        for path, body in ((client,content), (dest/"SKILL.md",guide)):
            with path.open("xb") as f:
                f.write(body.encode("utf-8"))
            files[path] = body.encode("utf-8")
        yield client
    finally:
        for path, data in reversed(files.items()):
            if (not dest.is_symlink() and not dest.is_junction()
                    and not path.parent.is_symlink() and not path.parent.is_junction()
                    and not path.is_symlink() and path.is_file() and path.read_bytes()==data):
                path.unlink()
        for d in (client.parent, dest):
            if not d.is_junction() and not d.is_symlink() and d.is_dir() and not any(d.iterdir()):
                d.rmdir()
        if dest.exists():
            print("Local changes retained. Check the temporary skill.",file=sys.stderr)


def run(directory, seconds, parent):
    trial = Trial(directory, seconds)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port = sock.getsockname()[1]
        app = transport(trial.handle, ["127.0.0.1"])
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="error",
                                               proxy_headers=False, timeout_graceful_shutdown=2))
        finished = threading.Event()
        def stop():
            while not finished.wait(.25):
                if time.monotonic() >= trial.deadline or (trial.directory/"stop").exists():
                    server.should_exit = True
                    return
        with temporary_skill(parent, port, int(time.time()+seconds)):
            threading.Thread(target=stop, daemon=True).start()
            try:
                print(json.dumps(dict(port=port,orders=trial.orders)),flush=True)
                server.run(sockets=[sock])
            finally:
                finished.set()
    print("Local trial stopped",flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory",type=Path)
    parser.add_argument("--seconds",type=int,default=MAX_SECONDS)
    parser.add_argument("--install-temporarily",action="store_true",required=True)
    args = parser.parse_args()
    run(args.directory,args.seconds,Path.home()/".codex"/"skills")
