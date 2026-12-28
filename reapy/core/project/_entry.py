"""Identity and access shared by project markers and regions."""

import math

import reapy
from reapy import reascript_api as RPR
from reapy.core import ReapyObject


def _string(pid, entry, key):
    result = RPR.GetSetRegionOrMarkerInfo_String(pid, entry, key, "", False)
    if not result[0]:
        raise LookupError("Cannot read marker or region " + key)
    return result[4]


def _guid(pid, entry):
    if not entry or not int(entry.split(")")[-1], 16):
        raise LookupError("Marker or region no longer exists")
    guid = _string(pid, entry, "GUID")
    if not guid:
        raise LookupError("Missing marker or region GUID")
    return guid


def _matches(pid, is_region, number=None):
    for i in range(RPR.GetNumRegionsOrMarkers(pid)):
        entry = RPR.GetRegionOrMarker(pid, i, "")
        kind = RPR.GetRegionOrMarkerInfo_Value(pid, entry, "B_ISREGION")
        if bool(kind) != is_region:
            continue
        if number is None or number == RPR.GetRegionOrMarkerInfo_Value(
                pid, entry, "I_NUMBER"):
            yield entry


def entries(project, cls):
    return [cls(project, guid=_guid(project.id, entry))
            for entry in _matches(project.id, cls._is_region)]


def add_entry(project, cls, start, end, name, color):
    # RPC transports RGB tuples as JSON arrays.
    if isinstance(color, (tuple, list)):
        color = reapy.rgb_to_native(color) | 0x1000000
    entry = RPR.AddRegionOrMarker(
        project.id, cls._is_region, start, end, name, -1, color
    )
    return cls(project, guid=_guid(project.id, entry))


class TimelineEntry(ReapyObject):

    def __init__(self, parent_project=None, index=None, parent_project_id=None,
                 guid=None):
        if parent_project_id is None:
            if parent_project is None:
                raise ValueError("A parent project is required")
            parent_project_id = parent_project.id
        self.project_id = parent_project_id
        self.project = reapy.Project(parent_project_id)
        if guid is None:
            if index is None:
                raise ValueError("A display number or GUID is required")
            with reapy.inside_reaper():
                guid = self._unique_guid(index)
        self._guid = guid

    @property
    def guid(self):
        """Persistent GUID within the project."""
        return self._guid

    def _unique_guid(self, number):
        matches = list(_matches(self.project_id, self._is_region, number))
        if len(matches) != 1:
            raise LookupError("Missing or ambiguous display number {}".format(number))
        return _guid(self.project_id, matches[0])

    @property
    def _kwargs(self):
        return {"parent_project_id": self.project_id, "guid": self.guid}

    def _resolve(self):
        pid = self.project_id
        entry = RPR.GetRegionOrMarker(pid, -1, self.guid)
        if (_guid(pid, entry) != self.guid or
                bool(RPR.GetRegionOrMarkerInfo_Value(pid, entry, "B_ISREGION"))
                != self._is_region):
            raise LookupError("Marker or region identity changed")
        return entry

    @reapy.inside_reaper()
    def _value(self, key):
        return RPR.GetRegionOrMarkerInfo_Value(self.project_id, self._resolve(), key)

    @reapy.inside_reaper()
    def _set_time(self, key, value):
        if not math.isfinite(value):
            raise ValueError("Expected a finite time in seconds")
        # The native setter can return zero even on success.
        RPR.SetRegionOrMarkerInfo_Value(self.project_id, self._resolve(), key, value)
        if not math.isclose(self._value(key), value, rel_tol=0., abs_tol=1e-9):
            raise RuntimeError("REAPER did not apply the requested time")

    @property
    def index(self):
        """Current display number, which need not be unique."""
        return int(self._value("I_NUMBER"))

    @reapy.inside_reaper()
    @property
    def name(self):
        """Current marker or region name."""
        return _string(self.project_id, self._resolve(), "P_NAME")

    @reapy.inside_reaper()
    def delete(self):
        """Delete this entry by its current global enumeration index."""
        index = int(self._value("I_INDEX"))
        if not RPR.DeleteProjectMarkerByIndex(self.project_id, index):
            raise RuntimeError("Cannot delete marker or region")
