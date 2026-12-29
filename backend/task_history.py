"""Scoped ledger reads. Fetch event rows in revision order, independently of task count."""


def read_tasks(db,scope):
    tasks = {}
    for t in db.execute("""SELECT t.id,t.state,t.rev,t.created,g.title,g.criterion,g.source
          FROM tasks t JOIN goals g ON t.scope=g.scope AND t.goal=g.id
          WHERE t.scope=? ORDER BY t.rowid DESC""",(scope,)):
        tasks[t["id"]] = dict(t,events=[],outcomes=[])
    for key,query in (
        ("events","SELECT task,rev,action,payload,at,origin FROM events WHERE scope=? ORDER BY task,rev"),
        ("outcomes","SELECT task,rev,result,evidence,kind FROM outcomes WHERE scope=? ORDER BY task,rev"),
    ):
        for record in db.execute(query,(scope,)):
            row=dict(record)
            task=tasks.get(row.pop("task"))
            if task is not None:
                task[key].append(row)
    return list(tasks.values())


def compact(model):
    """Only the HTTP view is shortened. Analytics always receive full evidence."""
    retained=0
    for task in model.get("tasks",[]):
        task.pop("outcomes",None)
        if task["source"] not in ("manual","verify-v1") or task["state"]!="done":
            continue
        retained+=1
        if retained<=30:
            continue
        events=task["events"]
        task["archived"]=True
        task["fromCodex"]=bool(events and events[0]["origin"]=="codex" and events[-1]["origin"]=="app")
        task["events"]=[]
        task["criterion"]=""
    return model


def records(db,scope,c):
    if not c.task or not c.rev or c.plan or c.criterion or c.title or c.value:
        raise ValueError("Invalid history request")
    task=db.execute("""SELECT g.criterion FROM tasks t JOIN goals g ON t.scope=g.scope AND t.goal=g.id
        WHERE t.scope=? AND t.id=? AND t.rev=? AND t.state='done' AND g.source IN ('manual','verify-v1')""",
        (scope,c.task,c.rev)).fetchone()
    if task is None:
        raise ValueError("Refresh history")
    rows=db.execute("SELECT rev,action,payload,at,origin FROM events WHERE scope=? AND task=? ORDER BY rev",
                    (scope,c.task))
    return dict(criterion=task["criterion"],events=[dict(row) for row in rows])
