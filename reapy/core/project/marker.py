from ._entry import TimelineEntry


class Marker(TimelineEntry):
    """A project marker identified by GUID, even after reordering."""

    _class_name = "Marker"
    _is_region = False

    @property
    def position(self):
        """Marker position in seconds."""
        return self._value("D_STARTPOS")

    @position.setter
    def position(self, position):
        """
        Set marker position.

        Parameters
        ----------
        position : float
            Marker position in seconds.
        """
        self._set_time("D_STARTPOS", position)
