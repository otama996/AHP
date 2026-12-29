"""Local App Server transport for read-only history queries and disposable integration tests."""
from contextlib import contextmanager
from queue import Queue
from threading import Thread
import json
import os
import shutil
import subprocess
import time


@contextmanager
def connect(home,cwd):
    binary=shutil.which("codex.exe") or shutil.which("codex")
    if not binary:
        raise FileNotFoundError("Missing CLI")
    env={k:v for k,v in os.environ.items() if k.upper() in
         ("PATH","SYSTEMROOT","COMSPEC","TEMP","TMP","WINDIR","PATHEXT","PROGRAMFILES","PROGRAMFILES(X86)")}
    env.update(CODEX_HOME=str(home),USERPROFILE=str(home),HOME=str(home),GIT_ALLOW_PROTOCOL="file",
               GIT_TERMINAL_PROMPT="0",NO_PROXY="127.0.0.1,localhost",
               HTTP_PROXY="http://127.0.0.1:1",HTTPS_PROXY="http://127.0.0.1:1")
    proc=subprocess.Popen([binary,"-c","analytics.enabled=false","app-server","--listen","stdio://"],
            cwd=cwd,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            encoding="utf8",creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    q=Queue()
    def receive():
        try:
            for line in proc.stdout:
                q.put(json.loads(line))
        finally:
            q.put(None)
    worker=Thread(target=receive,daemon=True)
    worker.start()
    seq=0
    def request(method,params,notify=False):
        nonlocal seq
        seq+=1
        body=dict(method=method,params=params)
        if not notify:
            body["id"]=seq
        proc.stdin.write(json.dumps(body)+"\n")
        proc.stdin.flush()
        if notify:
            return
        deadline=time.monotonic()+25
        while time.monotonic()<deadline:
            result=q.get(timeout=max(.01,deadline-time.monotonic()))
            if result is None:
                raise RuntimeError("Codex process exited")
            if result.get("id")==seq:
                if "error" in result:
                    raise RuntimeError(f'{method}: {result["error"].get("code")}')
                return result["result"]
        raise TimeoutError(method)
    try:
        request("initialize",dict(clientInfo=dict(name="ahp_local",title="AHP",version="1"),
                                  capabilities=dict(experimentalApi=True)))
        request("initialized",{},True)
        yield request
    finally:
        proc.stdin.close()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        worker.join(2)
        proc.stdout.close()
