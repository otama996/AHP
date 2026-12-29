"""Single-use local card tasks. Only the agent-run CLI process invokes GitHub CLI."""
import base64
from datetime import datetime
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from urllib.parse import quote
import webbrowser

import context_store as notes
import identity_export
from storage_paths import is_store

ROOT = Path(__file__).resolve().parents[1]
FILE = "AHP-identity.json"
TTL = 1800
OID = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})")
JOBS = """CREATE TABLE IF NOT EXISTS github_jobs_v1(
    scope TEXT PRIMARY KEY, ticket TEXT, expires INTEGER, request TEXT, result TEXT)"""
BASE = """CREATE TABLE IF NOT EXISTS github_sync_v1(
    scope TEXT, name TEXT, owner INTEGER, repo INTEGER, branch TEXT, sha TEXT, PRIMARY KEY(scope,name))"""
WAITING = ("waiting","need_cli","need_login")


class Failure(Exception):
    pass


def prompt(cmd, key):
    def ps(p):
        return "'" + str(p).replace("'","''") + "'"
    if is_store(ROOT):
        command = f"& {ps(ROOT/'AHP.exe')} --ahp-cli github {key} | Out-String -Stream"
    else:
        python = ROOT/"backend/.venv/Scripts/python.exe"
        if not python.is_file():
            python = ROOT/"desktop/dist/runtime/Scripts/python.exe"
        command = f"& {ps(python)} -B -E -s -X utf8 {ps(ROOT/'backend/github_agent.py')} {key}"
    actions = {
        "github_push":("创建或核对私有仓库，同步我已审核的名片，完整替换当前文件并回读验证",
                       "Create or verify the private repository, replace the card with the reviewed selection and verify it"),
        "github_create":("仅创建或核对私有仓库","Only create or verify the private repository"),
        "github_pull":("下载指定版本到本机待审","Download the selected revision for local review"),
        "github_history":("查询名片文件提交历史","List card file revisions"),
    }
    operation = actions[cmd.action][int(cmd.english)]
    revision = getattr(cmd,"commit","")
    target = cmd.repo + "/" + FILE + (" @ "+revision if revision else "")
    if cmd.english:
        task = (f"{operation}. Target: my GitHub account, {target}. Run the PowerShell command below on this PC. "
                "It expires after 30 minutes. Use only the AHP helper for card operations. "
                "If need_cli, install official GitHub CLI via winget (GitHub.cli), then retry. "
                "If need_login, help me register at https://github.com/signup if needed. Let me handle passwords, "
                "verification, terms and OAuth approval. Insert --login immediately after the ticket, before any pipe, then retry the original. "
                "Tell me before starting that login copies a temporary device code to paste only on github.com/login/device. "
                "Never read, print or request tokens, codes, clipboard, or card data. Stop on conflict or other failure. "
                "Report the verified result and repository only.")
    else:
        task = (f"请在本机为我{operation}。目标为我的 GitHub 账号下的 {target}。"
                "请执行下方 PowerShell 命令，30 分钟内有效。名片操作只用这个 AHP 助手。"
                "若返回 need_cli，使用 winget 安装官方 GitHub.cli 后重试。"
                "若返回 need_login，先确认我是否有账号。没有时请打开 https://github.com/signup 协助我注册，"
                "密码、验证、协议和授权由我本人完成。请先提醒我将自动复制的临时设备码仅粘贴到 github.com/login/device，"
                "再在同一条命令的任务码后、管道符前加上 --login 启动网页登录。完成授权后重试原命令。"
                "不要读取、索取或输出令牌、验证码、剪贴板或名片正文。遇到冲突或其他失败请停止并说明，"
                "不要绕过检查。只报告核实后的结果和仓库。")
    return f"AHP-GITHUB\n{task}\n{command}"


def reviewed(db,scope,cmd):
    data = notes.selected_notes(db,scope,cmd.selected)
    if not data:
        raise Failure("stale")
    artifact = identity_export.render(data,"json")
    if artifact["digest"] != cmd.reviewed:
        raise Failure("stale")
    return artifact["text"].encode("utf-8")


def row_for(db,scope):
    if notes.exists(db,"github_jobs_v1"):
        return db.execute("SELECT * FROM github_jobs_v1 WHERE scope=?",(scope,)).fetchone()


def describe(row):
    if not row:
        return {"status":"idle"}
    result = json.loads(row["result"])
    cmd = notes.parse(row["request"])
    result.update(repo=cmd.repo,operation=cmd.action,expires=row["expires"])
    if result["status"] in (*WAITING,"running"):
        if time.time()>=row["expires"]:
            return {"status":"expired","repo":cmd.repo}
        result["key"]=row["ticket"]
        if result["status"] in WAITING:
            result["prompt"]=prompt(cmd,row["ticket"])
    return result


def manage(store,cmd):
    readonly=isinstance(cmd,notes.GitHubStatus)
    if readonly and not store.path.is_file():
        return {"status":"idle"}
    with store.tx(readonly=readonly) as db:
        row=row_for(db,store.scope)
        if readonly:
            return describe(row)
        if isinstance(cmd,notes.GitHubCancel):
            if not row or cmd.key!=row["ticket"] or json.loads(row["result"])["status"] not in WAITING:
                return {"error":"stale"}
            db.execute("DELETE FROM github_jobs_v1 WHERE scope=?",(store.scope,))
            return {"status":"idle"}
        if row and describe(row)["status"]=="running":
            return {"error":"busy"}
        if isinstance(cmd,notes.GitHubPush):
            try:
                reviewed(db,store.scope,cmd)
            except Failure:
                return {"error":"stale"}
        if isinstance(cmd,notes.GitHubRead) and cmd.commit and cmd.action!="github_pull":
            return {"error":"invalid"}
        db.execute(JOBS)
        db.execute(BASE)
        db.execute("INSERT OR REPLACE INTO github_jobs_v1 VALUES(?,?,?,?,?)",
                   (store.scope,secrets.token_hex(16),int(time.time())+TTL,cmd.model_dump_json(),
                    json.dumps({"status":"waiting"})))
        return describe(row_for(db,store.scope))


def executable():
    paths=[Path(base)/"GitHub CLI/gh.exe" for name in ("ProgramW6432","ProgramFiles","ProgramFiles(x86)")
           if (base := os.getenv(name))]
    local = Path(os.getenv("LOCALAPPDATA") or Path.home())
    paths.append(local/"Programs/GitHub CLI/gh.exe")
    found=shutil.which("gh")
    if found:
        paths.append(Path(found))
    cache = Path(os.getenv("AHP_DOWNLOADS") or local/"AHP-desktop-tools")
    paths.append(cache/"github-cli/bin/gh.exe")
    for p in paths:
        if p.is_absolute() and p.is_file() and p.parent.resolve()!=Path.cwd().resolve():
            return str(p)
    raise Failure("need_cli")


def environment():
    # Use gh's signed-in account, never an inherited CI credential or a debug trace.
    env={k:v for k,v in os.environ.items() if k.upper() not in
         ("GH_TOKEN","GITHUB_TOKEN","GH_DEBUG","GH_HOST","GH_PROMPT_DISABLED","GH_REPO","GH_FORCE_TTY")}
    env.update(GH_NO_UPDATE_NOTIFIER="1", GH_NO_EXTENSION_UPDATE_NOTIFIER="1", NO_COLOR="1")
    env["GH_PROMPT_DISABLED"]="1"
    return env


def browser_login():
    # gh does not launch a browser without a TTY. Wait for its local clipboard
    # confirmation and never pass device codes or arbitrary URLs to the agent.
    args=[executable(),"auth","login","--hostname","github.com","--git-protocol","https",
          "--skip-ssh-key","--web","--clipboard"]
    def listen(p):
        for line in p.stderr:
            if b"copied to clipboard" in line:
                webbrowser.open("https://github.com/login/device")
            elif b"Failed to copy one-time code" in line or b"First copy your one-time code" in line:
                p.terminate()
                break
    try:
        with subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                              stderr=subprocess.PIPE,env=environment()) as proc:
            reader=threading.Thread(target=listen,args=(proc,),daemon=True)
            reader.start()
            try:
                code=proc.wait(timeout=900)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                code=1
            reader.join(timeout=2)
            return {"status":"login_failed" if code else "login_complete"}
    except OSError:
        return {"status":"login_failed"}


def invoke(args,body=None):
    try:
        return subprocess.run([executable(),*args],input=body or b"",capture_output=True,
                              env=environment(),timeout=90,check=False)
    except (OSError,subprocess.TimeoutExpired):
        raise Failure("network") from None


def api(path,method="GET",data=None,missing=False):
    args=["api","--hostname","github.com","--method",method,"-H","X-GitHub-Api-Version: 2026-03-10",path]
    if data is not None:
        args.extend(["--input","-"])
    p=invoke(args,json.dumps(data).encode() if data is not None else None)
    if p.returncode:
        if missing and b"HTTP 404" in p.stderr:
            return None
        if b"HTTP 401" in p.stderr or b"gh auth login" in p.stderr:
            raise Failure("need_login")
        if b"HTTP 409" in p.stderr or b"HTTP 422" in p.stderr:
            raise Failure("conflict")
        if b"HTTP 403" in p.stderr or b"HTTP 404" in p.stderr:
            raise Failure("access")
        raise Failure("network")
    if len(p.stdout)>512*1024:
        raise Failure("invalid")
    return json.loads(p.stdout)


def read_file(call,path,revision):
    result=call(path+"?ref="+quote(revision,safe=""),missing=True)
    if result is None:
        return "",None
    if (result.get("type")!="file" or result.get("path")!=FILE or result.get("encoding")!="base64"
            or not OID.fullmatch(result["sha"]) or result["size"]>96*1024):
        raise Failure("invalid")
    raw=base64.b64decode("".join(result["content"].split()),validate=True)
    if len(raw)!=result["size"]:
        raise Failure("invalid")
    return result["sha"],raw


def parse_card(raw,sha):
    obj=json.loads(raw.decode("utf-8-sig"))
    if (not isinstance(obj,dict) or set(obj)!={"schema","entries"} or obj["schema"]!="ahp.identity.v1"
            or not isinstance(obj["entries"],list) or not 1<=len(obj["entries"])<=24):
        raise Failure("invalid")
    entries=[]
    for entry in obj["entries"]:
        if not isinstance(entry,dict) or set(entry)!={"kind","project","text"}:
            raise Failure("invalid")
        entries.append(notes.Note(**entry,source="GitHub · "+sha[:12]))
    return entries


def check_job(db,scope,key,allowed):
    row=row_for(db,scope)
    if not row or row["ticket"]!=key or json.loads(row["result"])["status"] not in allowed:
        raise Failure("inactive")
    if time.time()>=row["expires"]:
        raise Failure("expired")
    return notes.parse(row["request"])


def sync(store,key,cmd,call):
    scope=store.scope
    def guard():
        with store.tx(readonly=True) as db:
            check_job(db,scope,key,("running",))
            if isinstance(cmd,notes.GitHubPush):
                return reviewed(db,scope,cmd)
    guard()
    user=call("user")
    login,owner=user["login"],user["id"]
    if not re.fullmatch(r"[A-Za-z0-9-]+",login) or type(owner) is not int:
        raise Failure("access")
    base="repos/"+login+"/"+cmd.repo
    path=base+"/contents/"+FILE
    with store.tx(readonly=True) as db:
        previous=db.execute("SELECT * FROM github_sync_v1 WHERE scope=? AND name=?",
                            (scope,cmd.repo.lower())).fetchone()
    if previous and previous["owner"]!=owner:
        raise Failure("account")
    repo=call(base,missing=True)
    if repo is None:
        if previous or cmd.action not in ("github_create","github_push"):
            raise Failure("access")
        guard()
        repo=call("user/repos","POST",{"name":cmd.repo,"private":True,"auto_init":True})
    def verify(data):
        if (data.get("private") is not True or data.get("visibility")!="private"
                or data["owner"]["id"]!=owner or data["owner"]["login"]!=login
                or data["name"].lower()!=cmd.repo.lower() or type(data["id"]) is not int):
            raise Failure("private")
        if data["id"]!=repo["id"] or data["default_branch"]!=repo["default_branch"]:
            raise Failure("conflict")
    verify(repo)
    branch=repo["default_branch"]
    if previous and previous["repo"]!=repo["id"]:
        raise Failure("account")
    result={"login":login,"status":"ready"}
    if cmd.action=="github_create":
        return result
    if cmd.action=="github_history":
        rows=call(base+"/commits?path="+FILE+"&per_page=30&sha="+quote(branch,safe=""))
        versions=[]
        for item in rows[:30]:
            if not OID.fullmatch(item["sha"]):
                raise Failure("invalid")
            date=datetime.fromisoformat(item["commit"]["committer"]["date"]).isoformat()
            versions.append(dict(commit=item["sha"],date=date))
        return dict(result,status="history",versions=versions)
    # Read and validate only the fixed identity file. Never follow a download URL.
    commit=getattr(cmd,"commit","")
    sha,raw=read_file(call,path,commit or branch)
    entries=parse_card(raw,sha) if raw is not None else []
    if cmd.action=="github_push":
        data=guard()
        if data!=raw:
            if previous:
                if previous["branch"]!=branch or previous["sha"]!=sha:
                    raise Failure("conflict")
            elif sha:
                raise Failure("conflict")
            verify(call(base))
            data=guard()
            payload={"message":"Sync AHP profile card","branch":branch,"content":base64.b64encode(data).decode()}
            if sha:
                payload["sha"]=sha
            written=call(path,"PUT",payload)
            sha,raw=read_file(call,path,branch)
            if raw!=data or not sha or written["content"]["sha"]!=sha:
                raise Failure("unverified")
            result["status"]="synced"
        else:
            result["status"]="unchanged"
    elif not raw:
        raise Failure("missing")
    with store.tx() as db:
        check_job(db,scope,key,("running",))
        if cmd.action=="github_pull":
            for statement in notes.SCHEMA:
                db.execute(statement)
            count=0
            for note in entries:
                added=notes.insert(db,scope,note)
                if added.get("error")=="full":
                    raise Failure("full")
                count+=int("id" in added)
            result.update(status="downloaded",added=count,skipped=len(entries)-count)
        if not commit:
            db.execute("INSERT OR REPLACE INTO github_sync_v1 VALUES(?,?,?,?,?,?)",
                       (scope,cmd.repo.lower(),owner,repo["id"],branch,sha))
    return dict(result,sha=sha)


def execute(store,key,call=api,login=False):
    if not re.fullmatch("[0-9a-f]{32}",key) or not store.path.is_file():
        return {"status":"inactive"}
    try:
        with store.tx() as db:
            cmd=check_job(db,store.scope,key,("need_login",) if login else WAITING)
            if not login:
                db.execute("UPDATE github_jobs_v1 SET result=? WHERE scope=?",
                           (json.dumps(dict(status="running")),store.scope))
        if login:
            return browser_login()
    except Failure as exc:
        return {"status":str(exc)}
    try:
        result=sync(store,key,cmd,call)
    except Failure as exc:
        result={"status":str(exc)}
    except Exception:
        result={"status":"invalid"}
    with store.tx() as db:
        db.execute("UPDATE github_jobs_v1 SET result=? WHERE scope=? AND ticket=?",
                   (json.dumps(result),store.scope,key))
    return result


if __name__=="__main__":
    import coach
    try:
        if len(sys.argv) not in (2,3) or (len(sys.argv)==3 and sys.argv[2]!="--login"):
            raise ValueError
        outcome=execute(coach.local_store(ROOT),sys.argv[1],login=len(sys.argv)==3)
    except Exception:
        outcome={"status":"unavailable"}
    print(json.dumps({k:v for k,v in outcome.items() if k!="versions"}))
