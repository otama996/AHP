"""All remote state, browser login and credentials in these tests are fictional."""
import base64
import io
import json
from types import SimpleNamespace

import pytest

import github_agent as gh
import coach
from test_coach import ledger
from test_context import approved,ref,request


def task(store,action="push",**options):
    return request(store,"github_"+action,repo="AHP-Profile",english=False,**options)


def reviewed(store,item):
    selection=[ref(item)]
    result=request(store,"preview",format="json",selected=selection)
    return dict(reviewed=result["digest"],selected=selection)


class Remote:
    def __init__(self):
        self.user=dict(login="garden",id=42)
        self.repo=None
        self.files={}
        self.writes=[]
        self.calls=[]

    def save(self,text,sha="b",rev="trunk"):
        raw=text.encode()
        self.files[rev]=dict(type="file",path=gh.FILE,encoding="base64",size=len(raw),
                             sha=sha*40,content=base64.b64encode(raw).decode())

    def __call__(self,path,method="GET",data=None,missing=False):
        self.calls.append(path)
        if method!="GET":
            self.writes.append(data)
        if path=="user":
            return self.user
        if path=="user/repos":
            assert method=="POST" and data==dict(private=True,auto_init=True,name="AHP-Profile")
            self.repo=dict(name=data["name"],private=True,visibility="private",owner=self.user,
                           default_branch="trunk",id=812)
            return self.repo
        base="repos/garden/AHP-Profile"
        if path==base:
            return self.repo
        if path.startswith(base+"/commits?"):
            return [{"sha":"c"*40,"commit":{"committer":{"date":"2026-01-01T00:00:00Z"}}}]
        assert path.startswith(base+"/contents/"+gh.FILE)
        if method=="PUT":
            assert data["branch"]=="trunk"
            assert data.get("sha")==self.files.get("trunk",{}).get("sha")
            self.save(base64.b64decode(data["content"]).decode(),"a")
            return dict(content=self.files["trunk"])
        assert missing
        return self.files.get(path.split("?ref=")[1])


def test_initial_sync_replay_and_history(ledger):
    r=Remote()
    item=approved(ledger,kind="profile",project="",text="本机独立开发者")
    approved(ledger,text="Do not send")
    fields=reviewed(ledger,item)
    job=task(ledger,**fields)
    assert "github_agent.py" in job["prompt"] and job["key"] in job["prompt"]
    assert item["note"]["text"] not in job["prompt"]
    assert gh.execute(ledger,job["key"],r)["status"]=="synced"
    assert request(ledger,"github_status")["status"]=="synced"
    assert len(r.writes)==2
    payload=json.loads(base64.b64decode(r.writes[-1]["content"]))
    assert payload["entries"]==[dict(text=item["note"]["text"],project="",kind="profile")]
    assert gh.execute(ledger,job["key"],r)=={"status":"inactive"}
    assert gh.execute(ledger,task(ledger,**fields)["key"],r)["status"]=="unchanged"
    assert len(r.writes)==2
    r.save(json.dumps(payload)+" ")
    assert gh.execute(ledger,task(ledger,**fields)["key"],r)["status"]=="conflict"
    assert len(r.writes)==2
    assert gh.execute(ledger,task(ledger,"pull")["key"],r)["skipped"]==1
    assert gh.execute(ledger,task(ledger,**fields)["key"],r)["status"]=="synced"
    assert r.writes[-1]["sha"]=="b"*40
    versions=gh.execute(ledger,task(ledger,"history")["key"],r)["versions"]
    assert versions[0]["commit"]=="c"*40
    payload["entries"][0]["text"]="Historic"
    r.save(json.dumps(payload),"d","c"*40)
    result=gh.execute(ledger,task(ledger,"pull",commit="c"*40)["key"],r)
    assert result["added"]==1
    imported=request(ledger,"view")["items"][0]
    assert imported["note"]["text"]=="Historic" and not imported["approved"]
    assert len(r.writes)==3


@pytest.mark.parametrize("case",["expired","cancel","replaced","clear","scope","unapprove","stale"])
def test_job_guards(ledger,case,monkeypatch):
    r=Remote()
    item=approved(ledger)
    fields=reviewed(ledger,item)
    assert task(ledger,**(fields|dict(reviewed="0"*64)))=={"error":"stale"}
    job=task(ledger,**fields)
    key=job["key"]
    if case=="expired":
        monkeypatch.setattr(gh,"time",SimpleNamespace(time=lambda:job["expires"]))
    if case=="cancel":
        request(ledger,"github_cancel",key=key)
    if case=="replaced":
        task(ledger,"create")
    if case=="clear":
        request(ledger,"clear",confirm="clear-context")
    if case=="scope":
        ledger=coach.Ledger(ledger.path,"other")
    if case=="unapprove":
        request(ledger,"unapprove",**ref(item))
    if case=="stale":
        request(ledger,"edit",**ref(item),note=item["note"]|dict(text="changed"))
    assert gh.execute(ledger,key,r)["status"] in ("inactive","expired","stale")
    assert not r.writes


@pytest.mark.parametrize("case",["public","owner","schema","changed","unverified"])
def test_refuse_unsafe_targets_and_verify_readback(ledger,case):
    r=Remote()
    assert gh.execute(ledger,task(ledger,"create")["key"],r)["status"]=="ready"
    fields=reviewed(ledger,approved(ledger))
    if case=="public":
        r.repo["private"]=False
    if case=="owner":
        r.repo["owner"]=dict(login="other",id=56)
    if case=="schema":
        r.save(json.dumps(dict(schema="ahp.identity.v1",entries=[dict(kind="profile",text="x",project="",approved=True)])))
    def call(*args,**kwargs):
        result=r(*args,**kwargs)
        if case=="changed" and len(r.calls)==5:
            r.repo["visibility"]="public"
        if case=="unverified" and len(r.writes)>1:
            r.save("tampered")
        return result
    result=gh.execute(ledger,task(ledger,**fields)["key"],call)
    assert result["status"] in ("private","invalid","unverified")
    assert len(r.writes)==(2 if case=="unverified" else 1)


def test_login_is_local_and_retriable(ledger,monkeypatch):
    r=Remote()
    job=task(ledger,"create")
    def unauthenticated(*args,**kwargs):
        raise gh.Failure("need_login")
    assert gh.execute(ledger,job["key"],unauthenticated)["status"]=="need_login"
    opened=[]
    class Login:
        def __init__(self,args,**kwargs):
            assert "--web" in args and "--clipboard" in args
            assert "GH_TOKEN" not in kwargs["env"]
            self.stderr=io.BytesIO(b"One-time code (fake-example) copied to clipboard\n")
        def __enter__(self):
            return self
        def __exit__(self,*args):
            pass
        def wait(self,timeout):
            return 0
    monkeypatch.setenv("GH_TOKEN","fake-example")
    monkeypatch.setattr(gh,"executable",lambda:"test-gh")
    monkeypatch.setattr(gh.subprocess,"Popen",Login)
    monkeypatch.setattr(gh.webbrowser,"open",opened.append)
    assert gh.execute(ledger,job["key"],login=True)=={"status":"login_complete"}
    assert opened==["https://github.com/login/device"]
    assert b"fake-example" not in ledger.path.read_bytes()
    assert gh.execute(ledger,job["key"],r)["status"]=="ready"
    assert gh.execute(ledger,job["key"],login=True)["status"]=="inactive"


def test_gh_api_wire(monkeypatch):
    calls=[]
    def fake(args,body):
        calls.append((args,body))
        return SimpleNamespace(returncode=0,stdout=b'{"id":42}',stderr=b"")
    monkeypatch.setattr(gh,"invoke",fake)
    assert gh.api("user/repos","POST",{"private":True})=={"id":42}
    args,body=calls[0]
    assert "github.com" in args and args[-2:]==["--input","-"]
    assert json.loads(body)=={"private":True}
    monkeypatch.setattr(gh,"invoke",lambda *args: SimpleNamespace(returncode=1,stderr=b"gh: Not Found (HTTP 404)"))
    assert gh.api("repos/test/name",missing=True) is None
    with pytest.raises(gh.Failure,match="access"):
        gh.api("repos/test/name")
