"""Preview or install the local reapy Action for 64-bit REAPER on Windows, macOS and Linux."""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys
from tempfile import NamedTemporaryFile

SCRIPT = Path(__file__).resolve().parents[1] / "reapy/reascripts/activate_reapy_server.py"
FILES = ("reaper.ini", "reaper-kb.ini")
ACTION = b"RS" + hashlib.sha1(b"ZX-Ning/reapy:local-server").hexdigest().encode()


def resource_candidates(platform, home, env):
    if platform == "win32":
        if env.get("APPDATA"):
            yield Path(env["APPDATA"]) / "REAPER"
        else:
            yield home / "AppData/Roaming/REAPER"
    elif platform == "darwin":
        yield home / "Library/Application Support/REAPER"
    elif platform == "linux":
        xdg = Path(env.get("XDG_CONFIG_HOME", ""))
        if xdg.is_absolute():
            yield xdg / "REAPER"
        yield home / ".config/REAPER"
        yield home / ".reaper"
    else:
        raise ValueError(f"Unsupported platform: {platform}")


def find_resource():
    for candidate in resource_candidates(sys.platform, Path.home(), os.environ):
        if (candidate / "reaper.ini").is_file():
            return candidate
    raise ValueError("Cannot locate reaper.ini. Pass --resource PATH.")


def compatible_name(path, platform):
    name = path.name.lower()
    if platform == "win32":
        return name.endswith(".dll")
    if platform == "darwin":
        return name.endswith(".dylib") or (name == "python" and
                                           "Python.framework" in path.parts)
    return platform == "linux" and (name.endswith(".so") or ".so." in name)


def find_library():
    if sys.platform == "win32":
        yield Path(sys.base_prefix) / f"python3{sys.version_info.minor}.dll"
    # Load the standalone upstream helper without importing reapy. Importing
    # the package would attempt an RPC connection during configuration.
    helper = SCRIPT.parents[1] / "config/shared_library.py"
    candidates = runpy.run_path(str(helper))["get_candidate_paths"]
    try:
        for value in candidates():
            if value and os.path.isabs(value):
                yield Path(value)
    except (OSError, AttributeError):
        # Some Unix systems do not provide dladdr through libdl.
        pass
    lib = Path(sys.base_prefix) / "lib"
    version = f"{sys.version_info.major}.{sys.version_info.minor}"
    if sys.platform == "darwin":
        yield lib / f"libpython{version}.dylib"
        yield Path(sys.base_prefix) / "Python"
    elif sys.platform == "linux":
        yield lib / f"libpython{version}.so.1.0"
        yield lib / f"libpython{version}.so"


def select_library(candidates, platform):
    for path in candidates:
        if path.is_file() and compatible_name(path, platform):
            return path.absolute()
    raise ValueError("No compatible shared library found. Pass --library PATH.")


def running(names):
    return any((name or "").casefold() in {"reaper", "reaper.exe"} for name in names)


def config_path(path):
    if any(c in str(path) for c in '\r\n"'):
        raise ValueError("Configuration paths cannot contain quotes or line breaks")
    return str(path).encode("utf-8")


def plan(before, library, script):
    if not before["reaper.ini"] or not script.is_file():
        raise ValueError("Missing existing reaper.ini or server script")
    values = {b"reascript": b"1", b"pythonlibpath64": config_path(library.parent),
              b"pythonlibdll64": config_path(library.name)}
    return {"reaper.ini": ini_patch(before["reaper.ini"], values),
            "reaper-kb.ini": register(before["reaper-kb.ini"] or b"", script)}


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
    path = config_path(script)
    nl = b"\r\n" if b"\r\n" in data else b"\n"
    if not data:
        nl = os.linesep.encode("ascii")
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
        if path.exists() and os.name == "posix":
            tmp.chmod(path.stat().st_mode & 0o777)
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
    parser.add_argument("--library", "--dll", type=Path, help="Path to the Python shared library")
    parser.add_argument("--restore", type=Path, help="Preview restoring an unchanged backup")
    parser.add_argument("--apply", action="store_true", help="Write the previewed changes")
    args = parser.parse_args()
    if sys.platform not in ("win32", "darwin", "linux") or sys.maxsize <= 2**32:
        parser.error("Requires 64-bit Python on Windows, macOS or Linux")
    try:
        root = (args.resource.expanduser() if args.resource else find_resource()).resolve()
        if any((root / name).is_symlink() for name in FILES):
            raise ValueError("Refusing to replace a symlinked configuration file")
        before = snapshot(root)
        if args.restore:
            after = restore(root, args.restore.expanduser())
        else:
            candidates = [args.library.expanduser()] if args.library else find_library()
            library = select_library(candidates, sys.platform)
            print("Resource:", root, "\nLibrary:", library, "\nAction:", SCRIPT)
            after = plan(before, library, SCRIPT)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    changes = [name for name in FILES if before[name] != after[name]]
    print("Changed files:", ", ".join(changes) or "none")
    if args.apply and changes:
        import psutil
        if running(p.info["name"] for p in psutil.process_iter(["name"])):
            parser.error("Close REAPER before applying changes")
        apply(root, before, after)
    elif not args.apply:
        print("Preview only. Use --apply with REAPER closed.")


if __name__ == "__main__":
    main()
