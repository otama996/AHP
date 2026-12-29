import json
from pathlib import Path
import subprocess
import sys
import shutil

import pytest

from dot_local import NAME, temporary_skill
from dot_trial import match


def lookup(script,order,shell="pwsh"):
    return subprocess.run([shell,"-NoProfile","-NonInteractive","-File",str(script),"-Order",order],
                          capture_output=True,timeout=12,text=True,errors="replace")


def test_existing_user_skill_not_overwritten(tmp_path):
    dest=tmp_path/NAME
    dest.mkdir()
    (dest/"SKILL.md").write_bytes(b"custom")
    with pytest.raises(FileExistsError):
        with temporary_skill(tmp_path,18763,0):
            pass
    assert (dest/"SKILL.md").read_bytes()==b"custom"


@pytest.mark.skipif(not shutil.which("pwsh"),reason="requires PowerShell")
def test_keep_user_edits_and_refuse_expired(tmp_path):
    with temporary_skill(tmp_path,18763,0) as script:
        other=tmp_path/NAME/"SKILL.md"
        other.write_bytes(b"edited")
        proc=lookup(script,"P1234ABCD")
        assert proc.returncode and not proc.stdout
    assert other.read_bytes()==b"edited" and not script.exists()


@pytest.mark.parametrize("shell",["pwsh","powershell"])
def test_desktop_query_and_revoke(tmp_path,shell):
    if not shutil.which(shell):
        pytest.skip("requires PowerShell")
    local=tmp_path/"测试 目录"
    events=tmp_path/"events"
    proc=subprocess.Popen([sys.executable,"-c",
        "from dot_local import run,Path,sys; run(Path(sys.argv[1]),20,Path(sys.argv[2]))",
        str(events),str(local)],cwd=Path(__file__).resolve().parent,stdout=subprocess.PIPE,text=True)
    try:
        params=json.loads(proc.stdout.readline())
        script=local/NAME/"scripts"/"lookup.ps1"
        skill=(local/NAME/"SKILL.md").read_text(encoding="utf-8")
        assert str(script) in skill and "__CLIENT__" not in skill
        assert lookup(script,"../secret",shell).returncode
        for order,case in params["orders"].items():
            output=lookup(script,order,shell)
            assert output.returncode==0,output.stderr
            data=json.loads(output.stdout)
            assert data["intervention"]==(case in "BC")
            assert match(events/"events.jsonl",order,data["receipt"],data["queriedAt"])
        assert len((events/"events.jsonl").read_text().splitlines())==4
    finally:
        if events.is_dir():
            (events/"stop").touch()
        proc.wait(timeout=25)
    assert proc.returncode==0 and not (local/NAME).exists()
