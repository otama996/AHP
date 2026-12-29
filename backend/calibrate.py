"""Offline threshold sensitivity audit. No raw identifiers, labels files or quotes in output."""
from behavior import MIN_CHATS, key, levels
from export_review import export


def audit(report):
    data = report["behavior"]
    cases = data["cases"]
    if len({key(c["quote"]) for c in cases}) != len(cases):
        raise ValueError("Duplicate excerpts")
    checks = {}
    for axis, scale in enumerate(data["scales"]):
        # Independent tally by stage rather than the best-per-chat implementation.
        counts = []
        for stage in range(1, len(scale["anchors"])+1):
            chats = {c["chat"] for c in cases if levels(c["facts"])[axis] >= stage}
            counts.append(len(chats))
        if counts != scale["cumulative"]:
            raise ValueError("Stage counts failed reconciliation")
        checks[scale["name"]] = dict(atLeast=counts,
                                      highestRepeated=dict(zip(["2","3","4"],scale["repeated"],strict=True)))
    actions = []
    for pattern in data["cross"]:
        refs = [cases[i] for i in pattern["refs"]]
        chats = {r["chat"] for r in refs}
        lost = 0
        for chat in chats:
            rest = [r for r in refs if r["chat"] != chat]
            if len({r["chat"] for r in rest})<2 or len({r["context"] for r in rest})<2:
                lost += 1
        if lost != pattern["lost"]:
            raise ValueError("Leave-one-out check failed")
        actions.append(dict(name=pattern["action"],chats=len(chats),
                            contexts=len(pattern["contexts"]),lost=lost,
                            repeated=pattern["repeatable"]))
    return dict(method=data["version"],minimum=MIN_CHATS,uniqueQuotes=len(cases),
                chats=data["chats"],scales=checks,cross=actions,sensitivity=data["checks"])


if __name__ == "__main__":
    import argparse
    import json
    parser=argparse.ArgumentParser()
    parser.add_argument("sources",nargs="+",choices=["ChatGPT","Codex"])
    args=parser.parse_args()
    output={s:audit(export(s)["items"][0]) for s in args.sources}
    print(json.dumps(output,ensure_ascii=False,indent=2))

