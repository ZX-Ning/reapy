# Local REAPER setup and API docs

Run commands from this checkout using Python 3.13 and a virtual environment.
The root `setup.py` still handles packaging. For development, install the tool
dependencies with `python -m pip install -r tools/requirements-docs.txt`.
The parent project can supply these dependencies through uv.

## Windows x64 local setup

1. Preview with `python tools/setup.py`. Check the resource directory, Python DLL
   and Action script path. Use `--resource PATH` for portable installs and
   `--dll PATH` to select a different compatible Python DLL. Keep this checkout
   in place. The Action points to its absolute path.
2. Close REAPER. Repeat the same command with `--apply` to back up the original
   files and update only the Python entries in `reaper.ini` and the server Action
   in `reaper-kb.ini`. The tool edits individual lines to preserve settings that
   Python's ConfigParser cannot parse. No Web Interface is added.
3. Start REAPER and run the **reapy local server** Action once per session.
   Search for `activate_reapy_server.py` if the Action list displays the filename.
4. In the external process, set local mode before importing reapy. From this
   repository root, run the following in Python.

```python
import os
os.environ["REAPY_LOCAL_ONLY"] = "1"
import reapy

if not reapy.dist_api_is_enabled():
    raise RuntimeError("Start the reapy local server Action in REAPER")
project = reapy.Project()
print(project.name, project.n_tracks)
```

The server listens on 127.0.0.1:2306. The local client skips HTTP discovery
and rejects other hosts. Existing REAPER Web Interfaces are left alone.
RPC clients can execute code in REAPER without authentication. Only run the
server on a trusted machine with trusted local processes. Stop the running
Action or exit REAPER when finished. In this fork, remote LAN clients cannot
reach the default server even if they used the upstream configuration.

### Recovery

Use `python tools/setup.py --restore BACKUP_DIRECTORY` to preview recovery.
Repeat with `--apply` and REAPER closed. Include the original `--resource`
argument if applicable. Restore checks both the backup and the current files.
If REAPER has since rewritten either file, compare the backup manually to avoid
discarding newer changes. Keep backups private. They contain local settings.

## Generate the Markdown reference

Run `python tools/build_reapy_docs.py` to generate `docs/api.md`, or pass
`--output PATH`. The generator reads this checkout's Sphinx configuration and
Python signatures and docstrings without connecting to REAPER. It writes only
the Markdown output. The mapping `docs/api.json` stays unchanged.

Run `python tools/test_local.py -v` for temporary configuration fixtures and
a loopback handshake test. These tests do not launch REAPER.
