import pytest
from coach import Ledger, Command, now
from test_coach import ledger, send
from test_transfer import create, complete
from task_history import compact


def test_read_count_and_archive_scope(ledger):
    send(ledger,"enable")
    def count():
        trace=[]
        with ledger.tx(readonly=True) as db:
            db.set_trace_callback(lambda sql: trace.append(sql.split()[0]))
            ledger.view(db,[],stamp=now())
        return trace.count("SELECT")
    initial=count()
    oldest=complete(ledger,create(ledger),redo=True)
    for i in range(30):
        complete(ledger,create(ledger))
    assert count()==initial
    before=ledger.path.read_bytes()
    state=compact(send(ledger,"view"))
    assert state["tasks"][29]["events"]
    archived=state["tasks"][30]
    assert archived["archived"] and archived["events"]==[] and archived["criterion"]==""
    c=Command(action="task_history",task=oldest["id"],rev=oldest["rev"])
    assert ledger.execute(c)==dict(criterion=oldest["criterion"],events=oldest["events"])
    assert ledger.path.read_bytes()==before
    with pytest.raises(ValueError):
        ledger.execute(c.model_copy(update={"rev":1}))
    other=Ledger(ledger.path,"other")
    send(other,"enable")
    with pytest.raises(ValueError):
        other.execute(c)
    send(ledger,"disable")
    with pytest.raises(PermissionError):
        ledger.execute(c)
