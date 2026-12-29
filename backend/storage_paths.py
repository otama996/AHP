"""Keep Store data outside the read-only, version-specific MSIX directory."""
import os
from pathlib import Path
import re


def writable_root(root: Path) -> Path:
    # The embedded Python can also be invoked outside the packaged process by
    # Codex. Both entry points need the same stable package family and scope.
    manifest = root / "AppxManifest.xml"
    marker = root / "config/store-family.txt"
    if not manifest.is_file() or not marker.is_file():
        return root
    family = marker.read_text(encoding="ascii").strip()
    local = Path(os.environ["LOCALAPPDATA"])
    if not local.is_absolute() or not re.fullmatch(r"[a-zA-Z0-9.-]{3,50}_[a-z0-9]{13}", family):
        raise ValueError("Invalid Store package data path")
    return local / "Packages" / family / "LocalState"
