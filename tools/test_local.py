"""Offline tests. No installed REAPER instance or user settings required."""
import os
from pathlib import Path, PurePosixPath
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import URLError
import warnings

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import setup

with patch.dict(os.environ, REAPY_LOCAL_ONLY="0"), patch(
    "urllib.request.urlopen", side_effect=URLError("offline")
), warnings.catch_warnings():
    warnings.simplefilter("ignore")
    from reapy.tools.network import machines, Server


class SetupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ini = b"\xef\xbb\xbf[REAPER]\r\nReaScript=0\r\n[other]\r\ndef\r\nraw=\xff"
        (self.root / "reaper.ini").write_bytes(self.ini)
        self.before = setup.snapshot(self.root)
        self.settings = {b"reascript": b"1", b"pythonlibdll64": b"python313.dll"}
        self.script = self.root / "test path" / "activate_reapy_server.py"
        self.after = {
            "reaper.ini": setup.ini_patch(self.ini, self.settings),
            "reaper-kb.ini": setup.register(b"", self.script),
        }

    def test_resource_locations(self):
        home = self.root / "home"
        custom = str(self.root / "config")
        cases = [
            ("win32", {"APPDATA": custom}, [Path(custom) / "REAPER"]),
            ("darwin", {}, [home / "Library/Application Support/REAPER"]),
            ("linux", {"XDG_CONFIG_HOME": custom}, [
                Path(custom) / "REAPER", home / ".config/REAPER", home / ".reaper"]),
            ("linux", {"XDG_CONFIG_HOME": "relative"}, [
                home / ".config/REAPER", home / ".reaper"]),
        ]
        for platform, env, expected in cases:
            with self.subTest(platform=platform, env=env):
                self.assertEqual(list(setup.resource_candidates(platform, home, env)), expected)

    def test_library_discovery(self):
        # Exercise the upstream helper loader without contacting a running host.
        lib = self.root / "libpython3.13.so.1.0"
        lib.touch()
        with patch.object(sys, "platform", "linux"), patch.object(
            setup.runpy, "run_path", return_value={"get_candidate_paths": lambda: [None, str(lib)]}
        ) as loader:
            self.assertEqual(setup.select_library(setup.find_library(), "linux"), lib)
            self.assertTrue(loader.call_args.args[0].endswith("shared_library.py"))
        with patch.object(sys, "platform", "darwin"), patch.object(
            sys, "base_prefix", str(self.root)
        ), patch.object(setup.runpy, "run_path", return_value={"get_candidate_paths": lambda: []}):
            path = self.root / "lib" / f"libpython{sys.version_info.major}.{sys.version_info.minor}.dylib"
            path.parent.mkdir()
            path.touch()
            self.assertEqual(setup.select_library(setup.find_library(), "darwin"), path)

    def test_library_variants(self):
        for platform, filename in [
            ("win32", "python313.dll"),
            ("darwin", "libpython3.13.dylib"),
            ("darwin", "Python.framework/Versions/3.13/Python"),
            ("linux", "libpython3.13.so.1.0"),
            ("linux", "libpython3.13.so"),
        ]:
            with self.subTest(platform=platform, filename=filename):
                path = self.root / filename
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
                self.assertEqual(setup.select_library([self.root / "missing", path], platform), path)
        with self.assertRaises(ValueError):
            setup.select_library([self.root / "python313.dll"], "darwin")

    def test_posix_config(self):
        before = {"reaper.ini": b"[REAPER]\ndef\n", "reaper-kb.ini": b"KEY 1\n"}
        self.script.parent.mkdir()
        self.script.touch()
        for name in ("libpython3.13.so.1.0", "libpython3.13.dylib", "Python"):
            library = PurePosixPath("/opt/Python SDK/\u97f3\u9891") / name
            result = setup.plan(before, library, self.script)
            self.assertEqual(result["reaper.ini"], (
                "[REAPER]\ndef\nreascript=1\npythonlibpath64=/opt/Python SDK/\u97f3\u9891\n"
                f"pythonlibdll64={name}\n").encode())
            self.assertNotIn(b"\r", result["reaper-kb.ini"])
            self.assertEqual(setup.plan(result, library, self.script), result)
        with self.assertRaises(ValueError):
            setup.register(b"", PurePosixPath('/tmp/invalid"name.py'))

    def test_process_names(self):
        for name in ("REAPER", "reaper", "REAPER.exe"):
            self.assertTrue(setup.running([None, name]))
        self.assertFalse(setup.running(["reaper_host64", "python"]))

    def test_cli_cycle(self):
        import psutil
        for platform, filename in [("linux", "libpython3.13.so.1.0"),
                                   ("darwin", "libpython3.13.dylib"),
                                   ("win32", "python313.dll")]:
            with self.subTest(platform=platform), patch.object(sys, "platform", platform):
                config = self.root / platform
                config.mkdir()
                (config / "reaper.ini").write_bytes(self.ini)
                lib = config / filename
                lib.touch()
                option = "--dll" if platform == "win32" else "--library"
                args = ["setup.py", "--resource", str(config), option, str(lib)]
                with patch.object(sys, "argv", args):
                    setup.main()
                    self.assertEqual(setup.snapshot(config), self.before)
                    args.append("--apply")
                    with patch.object(psutil, "process_iter", return_value=[]):
                        setup.main()
                        setup.main()
                    backup, = config.glob("reapy-backup-*")
                    args.extend(["--restore", str(backup)])
                    with patch.object(psutil, "process_iter", return_value=[]):
                        setup.main()
                    self.assertEqual(setup.snapshot(config), self.before)

    def test_preserve_bytes_and_repeat(self):
        ini = self.after["reaper.ini"]
        self.assertEqual(ini, self.ini.replace(b"ReaScript=0", b"ReaScript=1\r\npythonlibdll64=python313.dll"))
        self.assertEqual(setup.ini_patch(ini, self.settings), ini)
        kb = self.after["reaper-kb.ini"]
        self.assertEqual(setup.register(kb, self.script), kb)
        with self.assertRaises(ValueError):
            setup.register(kb, self.root / "activate_reapy_server.py")

    def test_restore(self):
        backup = setup.apply(self.root, self.before, self.after)
        self.assertEqual(setup.snapshot(self.root), self.after)
        old = setup.restore(self.root, backup)
        setup.apply(self.root, self.after, old)
        self.assertEqual(setup.snapshot(self.root), self.before)

    def test_changed_file_blocks_restore(self):
        backup = setup.apply(self.root, self.before, self.after)
        (self.root / "reaper.ini").write_bytes(b"later changes")
        with self.assertRaises(ValueError):
            setup.restore(self.root, backup)

    def test_rollback(self):
        write = setup.write

        def fail_second(path, data):
            if path.name == "reaper-kb.ini":
                raise OSError("simulated failure")
            write(path, data)

        with patch.object(setup, "write", fail_second), self.assertRaises(OSError):
            setup.apply(self.root, self.before, self.after)
        self.assertEqual(setup.snapshot(self.root), self.before)

    def test_reject_ambiguous(self):
        with self.assertRaises(ValueError):
            setup.ini_patch(self.ini + b"\n[reaper]\n", self.settings)

    @patch.dict(os.environ, REAPY_LOCAL_ONLY="1")
    def test_loopback_handshake(self):
        server = Server(0)
        self.addCleanup(server.close)
        host, port = server._socket.getsockname()
        self.assertEqual(host, "127.0.0.1")
        server.settimeout(5)
        worker = threading.Thread(target=server.accept)
        worker.start()
        with patch.dict(machines.CLIENTS), patch.object(
            machines.reapy.config, "REAPY_SERVER_PORT", port
        ), patch("urllib.request.urlopen", side_effect=AssertionError):
            machines.register_machine("localhost")
            connected = machines.CLIENTS["localhost"]
            self.addCleanup(connected.close)
            worker.join(6)
            self.assertEqual(len(server.connections), 1)
            for connection in server.connections.values():
                self.addCleanup(connection.close)
            with self.assertRaises(ValueError):
                machines.register_machine("remote.invalid")


if __name__ == "__main__":
    unittest.main()
