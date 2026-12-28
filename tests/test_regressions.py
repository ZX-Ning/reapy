"""Offline regression checks. Run with python -m unittest discover -s tests."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, PropertyMock, patch
import warnings

with patch.dict(os.environ, REAPY_LOCAL_ONLY="1"), \
        patch("socket.socket.connect", side_effect=ConnectionRefusedError), \
        warnings.catch_warnings():
    warnings.simplefilter("ignore", RuntimeWarning)
    import reapy
    from reapy.core.fx.fx_param import FXParam
    from reapy.core.project import project
    from reapy.core.reaper import reaper
    from reapy.core import envelope


class RegressionTests(unittest.TestCase):
    def setUp(self):
        self.p = reapy.Project("(ReaProject*)0x1234")
        context = patch.object(reapy, "inside_reaper")
        context.start()
        self.addCleanup(context.stop)

    def test_close(self):
        for dirty, valid, expected in [(False, False, "song.rpp"),
                                       (True, False, None),
                                       (True, True, None),
                                       (False, True, None)]:
            self.p._filename = None
            with self.subTest(dirty=dirty, valid=valid), \
                    patch.object(reapy.Project, "file_path", "song.rpp"), \
                    patch.object(reapy.Project, "has_valid_id", valid), \
                    patch.object(reapy.Project, "is_dirty", dirty), \
                    patch.object(reapy.Project, "is_current_project", True), \
                    patch.object(reapy.Project, "make_current_project"), \
                    patch.object(reapy, "perform_action") as action:
                self.p.close()
                action.assert_called_once_with(40860)
                self.assertEqual(self.p._filename, expected)

    def test_last_tab_reuses_pointer(self):
        with patch.object(reapy.Project, "file_path", new_callable=PropertyMock,
                          side_effect=["song.rpp", None]), \
                patch.object(reapy.Project, "has_valid_id", True), \
                patch.object(reapy.Project, "is_dirty", False), \
                patch.object(reapy.Project, "is_current_project", True), \
                patch.object(reapy.Project, "make_current_project"), \
                patch.object(reapy, "perform_action"):
            self.p.close()
            self.assertEqual(self.p._filename, "song.rpp")

    def test_failed_open_preserves_binding_and_cache(self):
        original = self.p.id
        with tempfile.TemporaryDirectory() as directory:
            filename = str(Path(directory) / "song.rpp")
            self.p._filename = filename
            with patch.object(reaper, "add_project_tab") as add:
                with self.assertRaises(FileNotFoundError):
                    reaper.open_project.__wrapped__(filename, True)
                add.assert_not_called()
            Path(filename).touch()
            wrong = Path(directory) / "Media" / "song.rpp"
            wrong.parent.mkdir()
            wrong.touch()
            other = Mock(id="other", file_path=str(wrong))
            with patch.object(reaper, "RPR"), patch.object(reapy, "Project", return_value=other):
                with self.assertRaises(RuntimeError):
                    reaper.open_project.__wrapped__(filename)
            with patch.object(reapy, "open_project", return_value=other):
                with self.assertRaises(RuntimeError):
                    self.p.open()
            self.assertEqual((self.p.id, self.p._filename), (original, filename))

    def test_undo_flags(self):
        with patch.object(project, "RPR") as api:
            self.p.end_undo_block("gain")
            api.Undo_EndBlock2.assert_called_once_with(self.p.id, "gain", -1)
            self.p.end_undo_block("manual", flags=0)
            api.Undo_EndBlock2.assert_called_with(self.p.id, "manual", 0)

    def test_parameter(self):
        setter = Mock(return_value=False)
        functions = {"SetParamNormalized": setter, "GetParam": Mock(return_value=(2, 2))}
        param = FXParam(2., Mock(parent_id="parent", fx_index=1), 2, functions)
        self.assertEqual(param.normalized, 0.)
        for value in (-.01, 1.01, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                param.normalized = value
        setter.assert_not_called()
        with self.assertRaises(RuntimeError):
            param.normalized = .25
        setter.assert_called_once_with("parent", 1, 2, .25)
        setter.return_value = True
        for value in (0., 1.):
            param.normalized = value
            setter.assert_called_with("parent", 1, 2, value)
        self.assertEqual(float(param), 2.)

    def test_envelopes(self):
        for cls in (reapy.Track, reapy.Take):
            for count in range(3):
                parent = Mock(spec=cls, id="parent", n_envelopes=count)
                envs = envelope.EnvelopeList(parent)
                with patch.object(envelope, "RPR") as api, patch.object(envelope, "Envelope") as make:
                    make.return_value._is_defined = True
                    self.assertEqual(len(list(envs)), count)
                    get = getattr(api, "Get" + cls.__name__ + "Envelope")
                    self.assertEqual([c.args[1] for c in get.call_args_list], list(range(count)))
                    if count:
                        envs[-1]
                        get.assert_called_with("parent", count - 1)
                    for invalid in (count, -count - 1):
                        with self.assertRaises(IndexError):
                            envs[invalid]
                    make.return_value._is_defined = False
                    with self.assertRaises(KeyError):
                        envs["missing"]
                    if cls is reapy.Track:
                        with self.assertRaises(KeyError):
                            envs["<VOLENV"]
                        api.GetTrackEnvelopeByChunkName.assert_called_once_with("parent", "<VOLENV")
