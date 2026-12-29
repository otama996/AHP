"""Rebuild due items from validated practice evidence. No separate mutable calendar."""
from datetime import datetime, timedelta

from drill_bank import TRACKS

VERSION="recall-v1"
INTERVALS=(3,7,14,30)
PRIORITY={"miss":0,"hint":1,"pass":2}


def update(cards,track,task,answer):
    index=answer["index"]
    key=(track,index)
    old=cards.get(key)
    at=datetime.fromisoformat(answer["at"])
    started=datetime.fromisoformat(task["created"])
    if at<started or (old and started<datetime.fromisoformat(old["at"])):
        raise ValueError("Nonmonotonic practice record")
    outcome="miss" if not answer["correct"] else "hint" if answer["hinted"] else "pass"
    ready=old and started>=datetime.fromisoformat(old["due"])
    if outcome=="pass" and old and not ready:
        # Repeating early cannot discharge or postpone an existing review.
        return
    stage=min(old["stage"]+1,len(INTERVALS)-1) if ready and outcome=="pass" else 0
    days={"miss":1,"hint":2,"pass":INTERVALS[stage]}[outcome]
    due=at+timedelta(days=days)
    if old and not ready:
        due=min(due,datetime.fromisoformat(old["due"]))
    cards[key]=dict(track=track,index=index,skill=answer["skill"],at=answer["at"],due=due.isoformat(),
                    outcome=outcome,stage=stage,task=task["id"][:8],rev=answer["rev"])


def validate(cards,track,task,indices,review):
    if review["version"]!=VERSION or len(review["basis"])!=len(indices):
        raise ValueError("Unknown schedule")
    for i,source in zip(indices,review["basis"],strict=True):
        if source!=cards[track,i] or datetime.fromisoformat(source["due"])>datetime.fromisoformat(task["created"]):
            raise ValueError("Invalid review evidence")


def schedule(cards,stamp):
    now=datetime.fromisoformat(stamp)
    # Keep other controls accessible if the local clock moved backwards.
    if any(datetime.fromisoformat(c["at"])>now for c in cards.values()):
        return dict(clockError=True,due=0,next=None,groups=[],items=[])
    items=sorted(cards.values(),key=lambda c:(c["due"],PRIORITY[c["outcome"]],c["track"],c["index"]))
    due=[c for c in items if datetime.fromisoformat(c["due"])<=now]
    groups=[]
    for track in dict.fromkeys(c["track"] for c in due):
        entries=[c for c in due if c["track"]==track]
        batch={}
        for c in entries:
            batch.setdefault(c["skill"],c)
            if len(batch)==3:
                break
        groups.append(dict(track=track,label=TRACKS[track],due=len(entries),basis=list(batch.values())))
    return dict(clockError=False,due=len(due),next=items[len(due)]["due"] if len(items)>len(due) else None,
                groups=groups,items=items)
