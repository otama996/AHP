"""Build an unsigned Store MSIX for local verification or Partner Center. No uploads."""
import argparse
import ctypes as c
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile

import prepare


BASE = Path(__file__).resolve().parent
TAURI = BASE / "src-tauri"
FOUNDATION = "http://schemas.microsoft.com/appx/manifest/foundation/windows10"
UAP = "http://schemas.microsoft.com/appx/manifest/uap/windows10"
RESTRICTED = "http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities"
LOGOS = ("StoreLogo", "Square150x150Logo", "Square44x44Logo")


def store_environment():
    tools = BASE / ".tools"
    env = os.environ.copy()
    if (tools / "cargo/bin/cargo.exe").is_file():
        env.update(CARGO_HOME=str(tools / "cargo"), RUSTUP_HOME=str(tools / "rustup"),
                   PATH=str(tools / "cargo/bin") + os.pathsep + env["PATH"])
    target = tools / "store-target"
    env["CARGO_TARGET_DIR"] = str(target)
    flags = env.get("CARGO_ENCODED_RUSTFLAGS", "")
    if not flags and env.get("RUSTFLAGS"):
        flags = "\x1f".join(env["RUSTFLAGS"].split())
    remap = f"--remap-path-prefix={BASE.parent}=ahp"
    env["CARGO_ENCODED_RUSTFLAGS"] = flags + "\x1f" + remap if flags else remap
    return env


def store_release():
    """Keep the Store build independent of the local EXE and NSIS output."""
    env = store_environment()
    target = Path(env["CARGO_TARGET_DIR"])
    subprocess.run([BASE / "node_modules/.bin/tauri.cmd", "build", "--no-bundle",
                    "--ci", "--", "--locked"], cwd=BASE, env=env, check=True)
    exe = target / "release/AHP.exe"
    binary = exe.read_bytes()
    for path in (str(BASE.parent), BASE.parent.as_posix()):
        if any(path.encode(enc) in binary for enc in ("utf-8", "utf-16-le")):
            raise ValueError("Store executable still contains the checkout path")
    return exe


def package_family(name, publisher):
    class PackageId(c.Structure):
        _fields_ = [("reserved", c.c_uint32), ("architecture", c.c_uint32),
                    ("version", c.c_uint64), ("name", c.c_wchar_p), ("publisher", c.c_wchar_p),
                    ("resource", c.c_wchar_p), ("publisher_id", c.c_wchar_p)]

    identity = PackageId(0, 9, 0, name, publisher, None, None)
    buf = c.create_unicode_buffer(100)
    status = c.windll.kernel32.PackageFamilyNameFromId(
        c.byref(identity), c.byref(c.c_uint32(len(buf))), buf)
    if status:
        raise c.WinError(status)
    return buf.value


def manifest(path, name, publisher, display, developer, version):
    ET.register_namespace("uap", UAP)
    ET.register_namespace("rescap", RESTRICTED)
    root = ET.Element("Package", xmlns=FOUNDATION, IgnorableNamespaces="uap rescap")
    add = ET.SubElement
    add(root, "Identity", Name=name, Publisher=publisher, Version=version, ProcessorArchitecture="x64")
    props = add(root, "Properties")
    add(props, "DisplayName").text = display
    add(props, "PublisherDisplayName").text = developer
    add(props, "Logo").text = r"Assets\StoreLogo.png"
    add(add(root, "Dependencies"), "TargetDeviceFamily", Name="Windows.Desktop",
        MinVersion="10.0.19041.0", MaxVersionTested="10.0.22621.0")
    resources = add(root, "Resources")
    for lang in ("zh-CN", "en-US"):
        add(resources, "Resource", Language=lang)
    app = add(add(root, "Applications"), "Application", Id="AHP",
              Executable="AHP.exe", EntryPoint="Windows.FullTrustApplication")
    add(app, f"{{{UAP}}}VisualElements", DisplayName=display, BackgroundColor="transparent",
        Description="AHP · AI Human Profile", Square150x150Logo=r"Assets\Square150x150Logo.png",
        Square44x44Logo=r"Assets\Square44x44Logo.png")
    add(add(root, "Capabilities"), f"{{{RESTRICTED}}}Capability", Name="runFullTrust")
    ET.indent(root)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--preview", action="store_true")
    mode.add_argument("--local-test", action="store_true", help="Separate Windows 11 unsigned test identity")
    parser.add_argument("--name")
    parser.add_argument("--publisher")
    parser.add_argument("--display")
    parser.add_argument("--developer")
    parser.add_argument("--family", help="Check package family name against Partner Center")
    parser.add_argument("--version", default="1.0.0.0")
    parser.add_argument("--output", type=Path, help="Separate build directory for submission checks")
    args = parser.parse_args()
    fields = (args.name, args.publisher, args.display, args.developer)
    if args.preview or args.local_test:
        if any(fields) or args.family:
            parser.error("Use preview or actual Partner Center identity, never both")
        fields = ("AHP.LocalPreview", "CN=AHP Local Preview", "AHP Preview", "AHP Local Preview")
        if args.local_test:
            fields = ("AHP.LocalStoreTest", "CN=AHP Local Preview, OID.2.25.311729368913984317654407730594956997722=1",
                      "AHP Local Test", "AHP Local Preview")
    elif not all(fields):
        parser.error("Supply all four Partner Center identity fields or use --preview")
    if not args.version.endswith(".0") or len(args.version.split(".")) != 4:
        parser.error("Store version must be a.b.c.0")
    family = package_family(*fields[:2])
    if args.family and args.family != family:
        parser.error("Package family does not match Partner Center")
    sdk = Path(os.environ["ProgramFiles(x86)"]) / "Windows Kits/10/bin"
    tool = max(sdk.glob("10.*/x64/makeappx.exe"),
               key=lambda p: tuple(map(int, p.parents[1].name.split("."))))
    release = json.loads((TAURI/"tauri.conf.json").read_bytes())["version"]
    out = args.output or BASE/"dist"/"store"
    out.mkdir(parents=True, exist_ok=True)
    label = "PREVIEW" if args.preview else "LOCALTEST" if args.local_test else "STORE"
    target = out/f"AHP-{release}-{label}-{args.version}-x64-unsigned.msix"
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        work = Path(tmp)
        tree = work/"app"
        if args.local_test:
            # Test the exact payload of the submission even if the linker embeds a timestamp.
            source = out/f"AHP-{release}-STORE-{args.version}-x64-unsigned.msix"
            subprocess.run([tool, "unpack", "/p", source, "/d", tree], check=True)
            if (tree/"AHP.exe").read_bytes() != (BASE/".tools/store-target/release/AHP.exe").read_bytes():
                raise ValueError("Build the Store package before creating its test copy")
        else:
            exe = TAURI / "target/release/AHP.exe" if args.preview else store_release()
            (tree/"Assets").mkdir(parents=True)
            # Rebuild from the allowlist. Never package the checkout or local database.
            prepare.runtime(tree, work)
            prepare.sources(tree)
            shutil.copyfile(exe, tree/"AHP.exe")
            if args.preview:
                shutil.copyfile(TAURI/"payload/THIRD-PARTY.txt", tree/"THIRD-PARTY.txt")
            else:
                prepare.notices(tree, store_env=store_environment())
            for logo in LOGOS:
                shutil.copyfile(TAURI/"icons"/(logo+".png"), tree/"Assets"/(logo+".png"))
        (tree/"config/store-family.txt").write_text(family, encoding="ascii")
        manifest(tree/"AppxManifest.xml", *fields, args.version)
        package = work/"temp.msix"
        subprocess.run([tool, "pack", "/d", tree, "/p", package], check=True)
        with zipfile.ZipFile(package) as archive:
            if archive.testzip() or "AppxSignature.p7x" in archive.namelist():
                raise ValueError("Expected an intact unsigned package")
            if "backend/.venv/Scripts/python.exe" not in archive.namelist():
                raise ValueError("Python runtime missing")
        package.replace(target)
    print(f"Unsigned {label}: {target}")
    print(f"Family: {family}")


if __name__ == "__main__":
    main()
