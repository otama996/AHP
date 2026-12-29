"""Real Codex CLI with an unreachable local-only fixture provider. Never use personal history."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from uuid import uuid4

from coach import Ledger
from codex_rpc import connect
from codex_sync import AppServer,synchronize


def verify(root):
    home=root/"home"
    home.mkdir()
    (home/"config.toml").write_text('model_provider="fixture"\n[model_providers.fixture]\nname="fixture"\n'
        'base_url="http://127.0.0.1:1/v1"\nwire_api="responses"\nrequest_max_retries=0\nstream_max_retries=0\n')
    store=Ledger(root/"demo.db",uuid4().hex)
    with connect(home,root) as ask:
        source=AppServer(ask)
        for index in (1,2):
            project=root/f"项目{index}"
            project.mkdir()
            (project/".git").mkdir()
            tid=ask("thread/start",dict(cwd=str(project),ephemeral=False,sandbox="read-only",
                approvalPolicy="never"))["thread"]["id"]
            ask("turn/start",dict(threadId=tid,input=[dict(type="text",text=f"导出样本 {index} sample@example.org",text_elements=[])]))
            for _ in range(30):
                sleep(.2)
                if len(list(source.threads()))==index and list(source.items(tid)):
                    break
            result=synchronize(store,[source],direct=True)
            assert result["threads"]==index and result["messages"]==index,result
            assert result["last"]["new"]==1
        replay=synchronize(store,[source],direct=True,full=True)
        assert replay["last"]["new"]==replay["last"]["edited"]==0
        with store.tx(readonly=True) as db:
            assert all("已隐藏" in row[0] and "@" not in row[0] for row in db.execute("SELECT body FROM hub_messages"))
        print("Real CLI, two fixture projects, list/items, incremental import, email masking, 0 replay duplicates.")
    sleep(.6)


if __name__=="__main__":
    with TemporaryDirectory(prefix="ahp-sync-") as tmp:
        verify(Path(tmp))
