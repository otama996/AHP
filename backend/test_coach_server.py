"""Isolated browser fixture, no real data, credentials or external inference."""
if __name__=="__main__":
    import sys
    from pathlib import Path
    from main import create_app,uvicorn
    from coach import Ledger,scoped
    temp=Path(sys.argv[1])
    # The retired workbench has its own disposable test build and origin.
    import os
    if "AHP_TEST_EXTENSION" in os.environ:
        import main
        from hashlib import sha256
        main.dist=str(Path(os.environ["AHP_TEST_EXTENSION"]).resolve())
        digest=sha256(main.dist.encode("utf-16-le" if os.name=="nt" else "utf-8")).hexdigest()
        main.EXTENSION_ORIGIN="chrome-extension://"+"".join(chr(97+int(x,16)) for x in digest[:32])
    if sys.argv[2:]==["--fixture-clock"]:
        # Only this separate browser fixture can advance time. No HTTP time override.
        from datetime import datetime,timedelta,timezone
        import coach
        def fixture_time():
            days=int((temp/"day.txt").read_text(encoding="ascii"))
            seconds=temp/"seconds.txt"
            offset=int(seconds.read_text(encoding="ascii")) if seconds.exists() else 0
            return (datetime(2026,1,1,12,tzinfo=timezone.utc)+timedelta(days=days,seconds=offset)).isoformat()
        coach.now=fixture_time
    app=create_app("sqlite:///"+(temp/"fixture.db").as_posix(),
                   coach_store=Ledger(temp/"coach.db",scoped("demo","demo","demo")))
    import codex_sync
    # This process can only read its disposable fixture, even when the test clicks opt-in.
    codex_sync.local_sources=lambda:[temp]
    worker=codex_sync.Worker(lambda:app.state.coach)
    app.state.sync_worker=worker
    worker.thread.start()
    uvicorn.run(app,host="127.0.0.1",port=0)
