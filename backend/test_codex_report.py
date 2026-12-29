"""Report-only mode uses disposable ledgers and generated sample profiles."""
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig

import pytest

import coach
import codex_report as cli
import export_review
import local_review
from test_monthly import date_at
from test_coach import send
from test_transfer import complete, create, report
from test_routine import action as routine
from test_impact import action as impact
from test_report_view import seed


def test_missing_and_revoked_never_enable_or_substitute_demo(tmp_path,monkeypatch,capsys):
    monkeypatch.setattr(cli,"ROOT",tmp_path)
    assert cli.main([])==1
    assert "尚无成长记录库" in capsys.readouterr().out
    assert not (tmp_path/"data").exists()
    store = coach.local_store(tmp_path)
    send(store,"enable")
    send(store,"disable")
    before = store.path.read_bytes()
    assert cli.main(["monthly"])==1
    message = capsys.readouterr().out
    assert "关闭" in message and "验收" not in message
    assert store.path.read_bytes()==before


def test_overview_and_local_plan_week_only_expose_aggregates(tmp_path,monkeypatch):
    store = coach.local_store(tmp_path)
    date_at(monkeypatch,"2026-01-01T10:00")
    send(store,"enable")
    routine(store,"enable")
    t = complete(store,create(store),redo=True)
    date_at(monkeypatch,"2026-01-09T12:00")
    complete(store,create(store))
    before = store.path.read_bytes()
    output = cli.periods("overview","current",False,tmp_path)
    assert "计划周" in output and "2026-01-08 至 2026-01-14" in output
    assert "2026-01-01 至 2026-01-31" in output and "| 本期 | 2 | 1 | 1 | 1 |" in output
    previous = cli.periods("weekly","previous",False,tmp_path)
    assert previous==cli.periods("weekly","2026-01-06",False,tmp_path)
    assert "2026-01-01 至 2026-01-07" in previous
    assert not any(s in output+previous for s in ("练习","计时","专注","成长计划","工作台","列出 AHP"))
    assert all(word not in output+previous for word in ("private",t["id"][:8],store.scope[:8],str(tmp_path)))
    assert store.path.read_bytes()==before
    with pytest.raises(cli.Unavailable,match="没有上一期"):
        cli.periods("monthly","previous",False,tmp_path)


def test_closed_month_compares_matching_samples(tmp_path,monkeypatch):
    store = coach.local_store(tmp_path)
    date_at(monkeypatch,"2024-01-01T10:00")
    send(store,"enable")
    impact(store,"enable")
    for month in (1,2):
        for day in (1,8,29):
            date_at(monkeypatch,f"2024-0{month}-{day:02}T15:00")
            report(store,complete(store,create(store),redo=month==2 and day==29),minutes=50-10*month)
    date_at(monkeypatch,"2024-03-01T00:01")
    text = cli.periods("monthly","previous",False,tmp_path)
    assert text==cli.periods("monthly","2024-02",False,tmp_path)
    assert "2024-02-29" in text and "返工次数变化 +1" in text
    assert "耗时中位数 -10 分钟" in text and "首次通过率 -33.3 个百分点" in text
    assert "private" not in text
    with pytest.raises(cli.Unavailable):
        cli.periods("monthly","2024-04",False,tmp_path)


@pytest.mark.parametrize("kind,period",[("weekly","2024-02-30"),("monthly","2024-13"),
                                         ("monthly","2024-1"),("overview","2024-01")])
def test_invalid_period(kind,period,tmp_path):
    with pytest.raises(cli.Unavailable):
        cli.periods(kind,period,True,tmp_path)


def test_demo_never_reads_a_personal_source(monkeypatch,capsys):
    def reject(*args):
        pytest.fail("attempted to open a personal source")
    monkeypatch.setattr(coach,"local_store",reject)
    monkeypatch.setattr(export_review,"export",reject)
    assert cli.main(["--demo"])==0
    output = capsys.readouterr().out
    assert "虚构示例" in output and "月报" in output and "周报" in output
    assert cli.main(["profile","--demo"])==1


def test_only_six_profile_metrics_no_quotes_or_raw_errors(tmp_path,monkeypatch,capsys):
    monkeypatch.setattr(cli,"ROOT",tmp_path)
    seed(tmp_path/"ahp.db")
    monkeypatch.setattr(export_review,"DATA",tmp_path)
    monkeypatch.setattr(local_review,"DATA",tmp_path)
    assert cli.main(["profile","--source","chatgpt"])==0
    text = capsys.readouterr().out
    assert all(f"| {name} |" in text for name in cli.DIMENSIONS)
    assert "金融素养 | 证据不足" in text
    assert all(word not in text for word in ("合成样本","合成测试报告","private",str(tmp_path)))
    saved = export_review.export("ChatGPT")
    monkeypatch.setattr(export_review,"export",lambda _:saved)
    joint = cli.profile("joint")
    assert "综合评分" in joint and "分析置信度" in joint and "合成样本" not in joint
    def broken(source):
        raise RuntimeError("private saved quotation")
    monkeypatch.setattr(export_review,"export",broken)
    assert cli.main(["profile"])==2
    assert "private" not in capsys.readouterr().out


@pytest.mark.skipif(os.name!="nt",reason="Windows launcher")
def test_windows_launcher_works_without_browser_config_or_server(tmp_path):
    # Do not launch a second copy of the app, even if the launcher regresses.
    root = tmp_path/"中文 副本"
    root.mkdir()
    shutil.copy(cli.ROOT/"open-ahp.ps1",root)
    backend = root/"backend"
    backend.mkdir()
    for file in (cli.ROOT/"backend").glob("*.py"):
        if not file.name.startswith("test_") and file.name!="main.py":
            shutil.copy(file,backend)
    scripts = backend/".venv"/"Scripts"
    scripts.mkdir(parents=True)
    subprocess.run([sys.executable,"-m","venv","--without-pip",str(scripts.parent)],check=True)
    deps = scripts.parent/"Lib"/"site-packages"/"test-deps.pth"
    deps.write_text(sysconfig.get_path("purelib")+"\n",encoding="utf-8")
    for name in ("powershell.exe","pwsh.exe"):
        shell = shutil.which(name)
        if not shell:
            continue
        cmd = [shell,"-NoProfile","-NonInteractive","-File",str(root/"open-ahp.ps1")]
        result = subprocess.run(cmd+["-Demo"],cwd=tmp_path,capture_output=True,timeout=25)
        assert result.returncode==0 and "虚构示例" in result.stdout.decode("utf-8")
        assert not (root/"data").exists()
    from test_companion import run, edit
    from test_fieldwork import change
    store=coach.local_store(root)
    send(store,"enable")
    change(store)
    edit(store,"enable")
    for name in ("powershell.exe","pwsh.exe"):
        shell = shutil.which(name)
        if not shell:
            continue
        run(store,"tested","deliver")
        run(store,"deliver")
        def launch(*args):
            cmd=[shell,"-NoProfile","-NonInteractive","-File",str(root/"open-ahp.ps1"),*args]
            return subprocess.run(cmd,cwd=tmp_path,capture_output=True,timeout=25,encoding="utf-8")
        pending=launch("-Report","pending")
        codes=re.findall(r"\| ([a-f0-9]{12}) \|",pending.stdout)
        assert pending.returncode==0 and len(codes)==2
        assert launch("-Accept",codes[0]).returncode!=0
        receipt=launch("-Accept",",".join(codes),"-Reviewed")
        assert receipt.returncode==0 and "通过 2 项" in receipt.stdout
        assert not send(store,"view")["companion"]["drafts"]
