import reapy
from reapy import reascript_api as RPR
from reapy.core import ReapyObject
import typing as ty


class Marker(ReapyObject):

    project: reapy.Project
    project_id: str

    @property
    def guid(self) -> str: ...

    def __init__(self,
                 parent_project: ty.Optional[reapy.Project] = None,
                 index: ty.Optional[int] = None,
                 parent_project_id: ty.Optional[str] = None,
                 guid: ty.Optional[str] = None) -> None:
        ...

    @property
    def index(self) -> int: ...

    @property
    def name(self) -> str: ...

    def delete(self) -> None: ...

    @property
    def position(self) -> float:
        """
        Return marker position.

        Returns
        -------
        position : float
            Marker position in seconds.
        """
        ...

    @position.setter
    def position(self, position: float) -> None:
        """
        Set marker position.

        Parameters
        ----------
        position : float
            Marker position in seconds.
        """
        ...
