import pytest
from coach import Command, Ledger
from test_coach import command,send,ledger
from training import LESSON,recommendations


def test_plans():
    cases=[dict(chat="G1",item="G2",quote="private",start=0,end=7,revision=1)]
    report=dict(behavior=dict(cases=cases,scales=[
        dict(name="论证完整性",cumulative=[1,1,0,0],bins=[[],[0],[],[]]),
        dict(name="独立解决问题",cumulative=[1,0,0],bins=[[0],[],[]])]),
        portrait=dict(planId="abc"))
    plans=recommendations(report)
    assert len(plans)==2 and "private" not in str(plans)
    assert plans[0]["refs"][0]["chat"]=="G1"
    assert all(p["revision"]=="abc" for p in plans)
    assert not recommendations()[0]["refs"]


def test_skip_restore_adjust(ledger):
    send(ledger,"enable")
    state=send(ledger,"skip",plan=LESSON)
    assert not state["plans"]
    assert send(ledger,"restore",state["tasks"][0])["plans"]
    state=send(ledger,"accept",plan=LESSON,title="我的推理练习")
    assert state["tasks"][0]["title"]=="我的推理练习" and not state["plans"]
    with pytest.raises(ValueError):
        send(ledger,"accept",plan=LESSON)
    with pytest.raises(ValueError):
        send(ledger,"submit",state["tasks"][0])


def test_training_independent_transfer_and_feedback(ledger):
    send(ledger,"enable")
    t=send(ledger,"accept",plan=LESSON)["tasks"][0]
    assert "hint" in t["lesson"] and not t["lesson"]["hint"]
    wrong=command("answer",t,value="0")
    t=ledger.execute(wrong)["tasks"][0]
    assert t["lesson"]["hint"] and ledger.execute(wrong)["tasks"][0]==t
    with pytest.raises(ValueError):
        send(ledger,"answer",t,value="9")
    for i in "1021":
        t=send(ledger,"answer",t,value=i)["tasks"][0]
    assert t["lesson"]["index"]==4 and t["state"]=="active"
    t=send(ledger,"hint",t)["tasks"][0]
    t=send(ledger,"answer",t,value="0")["tasks"][0]
    assert t["state"]=="done" and t["lesson"]["first"]==3
    assert not t["lesson"]["transfer"]
    assert [o["result"] for o in t["outcomes"]]==["retry","assisted","first","first","first","assisted"]
    assert not send(ledger,"view")["plans"]
    with pytest.raises(ValueError):
        send(ledger,"answer",t,value="0")
