"""Preview or install the local reapy Action for 64-bit Windows REAPER."""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

SCRIPT = Path(__file__).resolve().parents[1] / "reapy/reascripts/activate_reapy_server.py"
FILES = ("reaper.ini", "reaper-kb.ini")
ACTION = b"RS" + hashlib.sha1(b"ZX-Ning/reapy:local-server").hexdigest().encode()


def ini_patch(data, settings):
    """Change only the requested keys, preserving unknown lines and byte encoding."""
    nl = b"\r\n" if b"\r\n" in data else b"\n"
    bom = data[:3] if data.startswith(b"\xef\xbb\xbf") else b""
    lines = data[len(bom):].splitlines(True)
    sections = [i for i, line in enumerate(lines) if line.strip().lower() == b"[reaper]"]
    if len(sections) != 1:
        raise ValueError("Expected exactly one [REAPER] section")
    start = sections[0] + 1
    end = next((i for i in range(start, len(lines)) if lines[i].lstrip().startswith(b"[")), len(lines))
    pending = dict(settings)
    for i in range(start, end):
        left, sep, value = lines[i].partition(b"=")
        key = left.strip().lower()
        if sep and key in settings:
            if key not in pending:
                raise ValueError(f"Duplicate setting: {key!r}")
            lines[i] = left + sep + pending.pop(key) + value[len(value.rstrip(b"\r\n")):]
    if pending:
        if not lines[end - 1].endswith(b"\n"):
            lines[end - 1] += nl
        lines[end:end] = [k + b"=" + v + nl for k, v in pending.items()]
    return bom + b"".join(lines)


def register(data, script):
    path = str(script).encode("utf-8")
    nl = b"\r\n" if b"\r\n" in data else b"\n"
    for line in data.splitlines():
        if line.startswith(b"SCR 4 0 ") and line.endswith((b'"' + path + b'"', b" " + path)):
            return data
        if ACTION in line or (line.startswith(b"SCR ") and b"activate_reapy_server.py" in line):
            raise ValueError("Conflicting reapy Action. Check the existing script path first.")
    if data and not data.endswith(b"\n"):
        data += nl
    return data + b'SCR 4 0 ' + ACTION + b' "Custom: reapy local server" "' + path + b'"' + nl


def snapshot(root):
    return {name: (root / name).read_bytes() if (root / name).exists() else None
            for name in FILES}


def digest(data):
    return None if data is None else hashlib.sha256(data).hexdigest()


def write(path, data):
    if data is None:
        path.unlink()
        return
    with NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        f.write(data)
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def apply(root, before, after):
    backup = root / ("reapy-backup-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    backup.mkdir(mode=0o700)
    for name, data in before.items():
        if data is not None:
            (backup / name).write_bytes(data)
    hashes = {k: [digest(before[k]), digest(after[k])] for k in FILES}
    (backup / "manifest.json").write_text(json.dumps(hashes), encoding="utf-8")
    print("Backup:", backup)
    if snapshot(root) != before:
        raise RuntimeError("Configuration changed during preview")
    done = []
    try:
        for name in FILES:
            if before[name] != after[name]:
                write(root / name, after[name])
                done.append(name)
    except Exception:
        for name in reversed(done):
            write(root / name, before[name])
        raise
    return backup


def restore(root, backup):
    backup = backup.resolve()
    if backup.parent != root or not backup.name.startswith("reapy-backup-"):
        raise ValueError("Use a backup from the selected resource directory")
    manifest = json.loads((backup / "manifest.json").read_text(encoding="utf-8"))
    old, current = snapshot(backup), snapshot(root)
    for name in FILES:
        if manifest[name] != [digest(old[name]), digest(current[name])]:
            raise ValueError(f"{name} changed. Review the backup manually to avoid losing edits.")
    return old


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resource", type=Path, help="REAPER resource directory")
    parser.add_argument("--dll", type=Path, help="64-bit Python DLL (default: current Python)")
    parser.add_argument("--restore", type=Path, help="Preview restoring an unchanged backup")
    parser.add_argument("--apply", action="store_true", help="Write the previewed changes")
    args = parser.parse_args()
    if sys.platform != "win32" or sys.maxsize <= 2**32:
        parser.error("This setup tool targets 64-bit Windows only")
    root = (args.resource or Path(os.environ["APPDATA"]) / "REAPER").resolve()
    before = snapshot(root)
    if args.restore:
        after = restore(root, args.restore)
    else:
        dll = (args.dll or Path(sys.base_prefix) / f"python3{sys.version_info.minor}.dll").resolve()
        if not dll.is_file() or not SCRIPT.is_file() or not before["reaper.ini"]:
            parser.error("Missing Python DLL, server script or existing reaper.ini")
        print("Resource:", root, "\nDLL:", dll, "\nAction:", SCRIPT)
        values = {b"reascript": b"1", b"pythonlibpath64": str(dll.parent).encode(),
                  b"pythonlibdll64": dll.name.encode()}
        after = {"reaper.ini": ini_patch(before["reaper.ini"], values),
                 "reaper-kb.ini": register(before["reaper-kb.ini"] or b"", SCRIPT)}
    changes = [name for name in FILES if before[name] != after[name]]
    print("Changed files:", ", ".join(changes) or "none")
    if args.apply and changes:
        import psutil
        if any((p.info["name"] or "").lower() == "reaper.exe"
               for p in psutil.process_iter(["name"])):
            parser.error("Close REAPER before applying changes")
        apply(root, before, after)
    elif not args.apply:
        print("Preview only. Use --apply with REAPER closed.")


if __name__ == "__main__":
    main()
