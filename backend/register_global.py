"""Reversible, user-scoped Codex integration. No trust edits or data authorization."""
import argparse
from hashlib import sha256
import json
import os
import re
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
import tomllib
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[1]
BEGIN="# >>> AHP global v1"
END="# <<< AHP global v1"


def checked(path):
    if any(p.is_symlink() or p.is_junction() for p in (path,*path.parents)):
        raise ValueError("Refusing a linked installation location")
    return path.read_bytes() if path.exists() else None


def write(path,data):
    if data is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True,exist_ok=True)
    with NamedTemporaryFile(dir=path.parent,delete=False) as out:
        out.write(data)
    try:
        os.replace(out.name,path)
    finally:
        Path(out.name).unlink(missing_ok=True)


def targets(home,user):
    return (home/"config.toml",home/"hooks.json",home/"skills"/"ahp-global"/"SKILL.md",
            home/"ahp-registration-v1.json")


def unique(pairs):
    if len(dict(pairs))!=len(pairs):
        raise ValueError("Duplicate JSON key")
    return dict(pairs)


def startup_entry(python,bridge,manifest,version,*,legacy=False):
    if not re.fullmatch("[a-f0-9]{32}",version) or any(
            c in str(path) for path in (python,bridge,manifest) for c in '"%$!&`\n\r'):
        raise ValueError("Unsupported hook arguments")
    command=f'"{python}" -E -s "{bridge}" "{manifest}" {version} hook'
    handler=dict(type="command",timeout=5,command=command)
    if not legacy:
        # Codex on Windows uses PowerShell. A quoted path alone is a string.
        handler["commandWindows"]="& "+command
    return dict(matcher="startup|resume",hooks=[handler])


CHECKS=("UserPromptSubmit","Stop")
ACTIVITY="PostToolUse"


def check_entry(startup,name):
    handler=startup["hooks"][0]
    entry={"hooks":[{k:(v.removesuffix(" hook")+" "+name if k in ("command","commandWindows") else v)
                     for k,v in handler.items()}]}
    if name==ACTIVITY:
        entry["matcher"]="^(Bash|apply_patch)$"
    return entry


def update_activity(group,record,startup,enable):
    items=group.get(ACTIVITY,[])
    expected=check_entry(startup,ACTIVITY)
    installed="activity" in record
    if (not isinstance(items,list) or
            [e for e in items if "global_bridge.py" in str(e)]!=([expected] if installed else [])):
        raise ValueError("Conflicting activity hook. Preserve existing settings.")
    if enable and not installed:
        record["activity"]={ACTIVITY:ACTIVITY in group}
        group.setdefault(ACTIVITY,[]).append(expected)
    elif not enable and installed:
        items.remove(expected)
        if not items and not record["activity"][ACTIVITY]:
            del group[ACTIVITY]
        del record["activity"]


def update_checks(group,record,startup,enable):
    if not enable and "activity" in record:
        update_activity(group,record,startup,False)
    installed=record.get("checks")
    if installed is not None and set(installed)!=set(CHECKS):
        raise ValueError("Incomplete checkpoint registration")
    for name in CHECKS:
        current=group.get(name,[])
        expected=check_entry(startup,name)
        if not isinstance(current,list):
            raise ValueError("Invalid hook list")
        own=[x for x in current if "global_bridge.py" in str(x)]
        if own!=([expected] if installed else []):
            raise ValueError("Checkpoint conflict. Preserve existing hooks.")
        if enable and not installed:
            record.setdefault("checks",{})[name]=name in group
            group.setdefault(name,[]).append(expected)
        elif not enable and installed:
            current.remove(expected)
            if not current and not installed[name]:
                del group[name]
    if not enable:
        record.pop("checks",None)


def apply(home,user,root=ROOT,python=Path(sys.executable),*,remove=False,repair=False,checks=None,activity=None):
    config,hooks,skill,manifest=targets(home,user)
    old={p:checked(p) for p in (config,hooks,skill,manifest)}
    content=(old[config] or b"").decode("utf-8-sig")
    parsed=tomllib.loads(content)
    hook_data=json.loads(old[hooks] or b'{"hooks":{}}',object_pairs_hook=unique)
    group=hook_data.setdefault("hooks",{})
    entries=group.setdefault("SessionStart",[])
    if not isinstance(entries,list):
        raise ValueError("Invalid startup hooks")
    if repair or checks is not None or activity is not None:
        if remove or not old[manifest]:
            raise ValueError("Expected an existing registration")
        record=json.loads(old[manifest],object_pairs_hook=unique)
        bridge=root/"backend"/"global_bridge.py"
        args=(python,bridge,manifest,record["version"])
        legacy=startup_entry(*args,legacy=True)
        current=startup_entry(*args)
        if (not python.is_file() or not bridge.is_file() or not old[skill]
                or sha256(old[skill]).hexdigest()!=record["skill"]
                or not record["block"] or content.count(record["block"])!=1
                or record["entry"] not in (legacy,current) or entries.count(record["entry"])!=1
                or sum("global_bridge.py" in str(e) for e in entries)!=1):
            raise ValueError("Unexpected AHP installation. Preserve edits and review before repair.")
        if activity is not None:
            if record["entry"]!=current or "checks" not in record:
                raise ValueError("Install and review request and stop checkpoints first")
            update_checks(group,record,current,True)
            update_activity(group,record,current,activity)
        elif checks is not None:
            if record["entry"]!=current:
                raise ValueError("Repair startup first")
            update_checks(group,record,current,checks)
        elif record["entry"]==current:
            return
        else:
            entries[entries.index(legacy)]=record["entry"]=current
        changes={hooks:(json.dumps(hook_data,ensure_ascii=False,indent=2)+"\n").encode(),
                 manifest:json.dumps(record).encode()}
    elif remove:
        if not old[manifest]:
            return
        record=json.loads(old[manifest])
        block=record["block"].encode()
        if (not old[config] or old[config].count(block)!=1 or entries.count(record["entry"])!=1
                or sha256(old[skill] or b"").hexdigest()!=record["skill"]):
            raise ValueError("AHP components changed. Preserve edits and review before uninstall.")
        text=old[config].replace(block,b"",1)
        tomllib.loads(text.decode("utf-8-sig"))
        if "checks" in record:
            expected=startup_entry(python,root/"backend"/"global_bridge.py",manifest,record["version"])
            update_checks(group,record,expected,False)
        entries.remove(record["entry"])
        if not entries and not record["sessionStart"]:
            del group["SessionStart"]
        hook_bytes=(json.dumps(hook_data,ensure_ascii=False,indent=2)+"\n").encode()
        if not record["hooks"] and hook_data=={"hooks":{}}:
            hook_bytes=None
        changes={config:text if text or record["config"] else None,hooks:hook_bytes,skill:None,manifest:None}
    else:
        bridge=root/"backend"/"global_bridge.py"
        if not python.is_file() or not bridge.is_file():
            raise FileNotFoundError("Missing interpreter or global bridge")
        if old[manifest] is not None or old[skill] is not None or skill.parent.exists() or BEGIN in content or (
                "ahp_global" in parsed.get("mcp_servers",{}) or (set(parsed.get("hooks",{}))-{"state"}) or "global_bridge.py" in str(entries)):
            raise ValueError("Conflicting registration or inline hooks. No settings changed.")
        quote=lambda p:json.dumps(str(p),ensure_ascii=False)
        version=uuid4().hex
        block=(f"\n{BEGIN}\n[mcp_servers.ahp_global]\ncommand = {quote(python)}\n"
               f'args = ["-E", "-s", "-u", {quote(bridge)}, {quote(manifest)}, "{version}"]\ncwd = {quote(root)}\n{END}\n')
        tomllib.loads(content+block)
        entry=startup_entry(python,bridge,manifest,version)
        body=(ROOT/"integrations"/"ahp-global"/"SKILL.md").read_bytes()
        record=dict(version=version,block=block,entry=entry,config=old[config] is not None,hooks=old[hooks] is not None,
                    sessionStart="SessionStart" in json.loads(old[hooks] or b"{}").get("hooks",{}),
                    skill=sha256(body).hexdigest())
        entries.append(entry)
        changes={config:(old[config] or b"")+block.encode(),
                 hooks:(json.dumps(hook_data,ensure_ascii=False,indent=2)+"\n").encode(),
                 skill:body,manifest:json.dumps(record).encode()}
    changed=[]
    try:
        for path,data in changes.items():
            if checked(path)!=old[path]:
                raise ValueError("Configuration changed during registration")
            write(path,data)
            changed.append(path)
    except Exception:
        for path in reversed(changed):
            write(path,old[path])
        raise
    if remove and skill.parent.is_dir() and not any(skill.parent.iterdir()):
        skill.parent.rmdir()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=["install","remove","status","repair-hook","checks-on","checks-off",
                                          "activity-on","activity-off"])
    op=parser.parse_args().action
    user=Path.home()
    home=Path(os.environ.get("CODEX_HOME") or user/".codex")
    if op=="status":
        print("AHP registration manifest:",targets(home,user)[-1].is_file())
    else:
        apply(home,user,remove=op=="remove",repair=op=="repair-hook",
              checks={"checks-on":True,"checks-off":False}.get(op),
              activity={"activity-on":True,"activity-off":False}.get(op))
        print("AHP user registration updated. Review hook trust separately.")
