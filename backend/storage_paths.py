"""Keep Store data outside the read-only, version-specific MSIX directory."""
import os
from pathlib import Path
import re


def is_store(root: Path) -> bool:
    return (root / "AppxManifest.xml").is_file() and (root / "config/store-family.txt").is_file()


def writable_root(root: Path) -> Path:
    # The desktop and CLI must share the stable package family across updates.
    if not is_store(root):
        return root
    family = (root / "config/store-family.txt").read_text(encoding="ascii").strip()
    local = Path(os.environ["LOCALAPPDATA"])
    if not local.is_absolute() or not re.fullmatch(r"[a-zA-Z0-9.-]{3,50}_[a-z0-9]{13}", family):
        raise ValueError("Invalid Store package data path")
    return local / "Packages" / family / "LocalState"
