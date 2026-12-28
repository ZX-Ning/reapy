"""Live checks for a disposable REAPER instance. Never run on a working session.

Use a separate empty saved project per function, with no tracks or markers,
120 BPM, 4/4, and ReaEQ available. For check_project use directory/test.rpp
with recording path Media and an empty decoy file at Media/test.rpp.
Pass a reapy.Project as p. The checks edit and save files and open tabs.
"""

import math
from pathlib import Path

import reapy
from reapy import reascript_api as R
from reapy.tools import json


def check_entries(p):
    R.AddProjectMarker2(p.id, False, 5., 0., "first", 9, 0)
    R.AddProjectMarker2(p.id, True, 12., 16., "verse", 7, 0)
    R.AddProjectMarker2(p.id, True, 21., 24., "other", 2, 0)
    a, b = p.regions
    assert (a.index, a.start, a.end, b.index) == (7, 12., 16., 2)
    copy = json.loads(json.dumps(a))
    marker = p.markers[0]
    marker.position = 20.
    copy.end = 17.
    assert (a.name, a.end, b.start, b.end) == ("verse", 17., 21., 24.)
    track = p.add_track()
    a.add_rendered_track(track)
    assert a.rendered_tracks == [track] and not b.rendered_tracks
    a.remove_rendered_track(track)
    assert not a.rendered_tracks
    a.delete()
    R.AddProjectMarker2(p.id, True, 12., 16., "replacement", 7, 0)
    try:
        copy.end = 19.
    except (LookupError, reapy.errors.DistError):
        pass
    else:
        raise AssertionError("stale reference accepted")
    assert p.regions[0].end == 16. and b.end == 24.
    entry = p.add_marker(12., "same time", (80, 90, 100))
    region = p.add_region(12., 18., "new")
    assert entry.position == region.start == 12. and region.end == 18.
    R.AddProjectMarker2(p.id, False, 42., 0., "shared", 42, 0)
    R.AddProjectMarker2(p.id, True, 42., 44., "shared", 42, 0)
    shared = reapy.Region(p, 42)
    shared.start = 41.
    assert shared.end == 44. and reapy.Marker(p, 42).position == 42.
    shared.add_rendered_track(track)
    assert shared.rendered_tracks == [track] and not b.rendered_tracks
    shared.delete()
    assert reapy.Marker(p, 42).position == 42.
    for pos in (30., 31.):
        R.AddProjectMarker2(p.id, False, pos, 0., str(pos), 8, 0)
    left, right = [m for m in p.markers if m.index == 8]
    right.position = 4.
    assert left.position == 30. and right.name == "31.0"
    try:
        reapy.Marker(p, 8)
    except (LookupError, reapy.errors.DistError):
        pass
    else:
        raise AssertionError("ambiguous number accepted")


def check_project(p, directory):
    path = directory / "test.rpp"
    track = p.add_track(name="same")
    p.add_track(name="same")
    guid = track.GUID
    master = p.master_track.GUID
    assert guid.startswith("{") and master.startswith("{")
    track.name = "target"
    R.SetOnlyTrackSelected(track.id)
    R.ReorderSelectedTracks(0, 0)
    assert p.tracks[0].GUID == guid
    p.save()
    assert Path(p.file_path) == path and Path(p.path) == directory / "Media"
    other = reapy.add_project_tab()
    assert other.file_path is None
    p.close()
    assert other.is_current_project
    p.open(in_new_tab=True)
    assert Path(p.file_path) == path and p._filename is None
    assert [t.name for t in p.tracks if t.GUID == guid] == ["target"]
    assert p.master_track.GUID == master
    return guid


def check_audio(p):
    track = p.add_track()
    item = R.CreateNewMIDIItemInProj(track.id, 0., 2., False)[0]
    take = reapy.Take(R.GetActiveTake(item))
    for obj, prefix in ((track, "TrackFX_"), (take, "TakeFX_")):
        add = getattr(R, prefix + "AddByName")
        for i in range(2):
            args = (False, -1) if obj is track else (-1,)
            assert add(obj.id, "ReaEQ", *args) == i
        fx = obj.fxs[1]
        read = getattr(R, prefix + "GetParamNormalized")
        original = read(obj.id, 0, 2)
        param = fx.params[2]
        snapshot = float(param)
        param.normalized = .25
        assert float(param) == snapshot
        assert math.isclose(fx.params[2].normalized, .25, abs_tol=1e-6)
        assert read(obj.id, 1, 2) == .25 and read(obj.id, 0, 2) == original
        # REAPER's bypass parameter is discrete. Check the applied value.
        bypass = getattr(R, prefix + "GetParamFromIdent")(obj.id, 1, ":bypass")
        if bypass >= 0:
            fx.params[bypass].normalized = .8
            assert fx.params[bypass].normalized == read(obj.id, 1, bypass)
            fx.params[bypass].normalized = 0.
        for n in range(3):
            envs = obj.envelopes
            assert len(list(envs)) == len(envs) == n
            if n:
                assert envs[-1].id == envs[n - 1].id
            if n < 2:
                fx.params[n].add_envelope()
    R.SetTempoTimeSigMarker(p.id, -1, 10., -1, -1, 87., 7, 8, False)
    assert p.time_signature_at(12.) == (7, 8, 87.)
    assert p.time_signature == (120., 4.)


def check_undo(p):
    track = p.add_track()
    R.TrackFX_AddByName(track.id, "ReaEQ", False, -1)
    R.CreateNewMIDIItemInProj(track.id, 0., 2., False)
    p.save()
    for mode in ("gain", "fx", "item", "relative"):
        project = reapy.open_project(p.file_path, in_new_tab=True)
        t = project.tracks[0]
        if mode == "fx":
            def read():
                return t.fxs[0].params[2].normalized
        elif mode == "item":
            def read():
                return t.items[0].position
        else:
            def read():
                return t.get_info_value("D_VOL")
        before = read()
        project.begin_undo_block()
        try:
            if mode == "fx":
                t.fxs[0].params[2].normalized = .27
            elif mode == "item":
                t.items[0].position = .27
            else:
                gain = before * 10 ** (-2 / 20) if mode == "relative" else .27
                t.set_info_value("D_VOL", gain)
        finally:
            project.end_undo_block(mode)
        assert read() != before and R.Undo_CanUndo2(project.id) == mode
        project.undo()
        assert math.isclose(read(), before, abs_tol=1e-6)
