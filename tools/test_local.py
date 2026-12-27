"""Offline tests. No installed REAPER instance or user settings required."""
import os
from pathlib import Path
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
