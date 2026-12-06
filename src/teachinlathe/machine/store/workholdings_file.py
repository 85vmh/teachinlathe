"""The workholdings, as a JSON file in [TeachInLathe] INTERNAL_CONFIGS:

    {"current_id": 0,
     "workholdings": [{"id": 0, "name": "Spindle Nose", "max_rpm": 3000,
                       "z_minus": 0.0, "stop_angle": null, "orient_on_stop": false}, ...]}

A key missing from one written before it existed reads as its default.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict
from typing import List, Optional, Tuple

from teachinlathe.machine.model.workholding import Workholding, Workholdings

log = logging.getLogger(__name__)


def _from_dict(data: dict) -> Workholding:
    angle = data.get("stop_angle")
    return Workholding(id=int(data["id"]),
                       name=str(data.get("name", "")),
                       max_rpm=max(0, int(data.get("max_rpm", 0))),
                       z_minus=float(data.get("z_minus", 0.0)),
                       stop_angle=None if angle is None else float(angle),
                       orient_on_stop=bool(data.get("orient_on_stop", False)))

FILE_NAME = "workholdings.json"


class WorkholdingsFile:
    def __init__(self, path: str) -> None:
        self._path = path

    @property
    def path(self) -> str:
        return self._path

    def load(self) -> Optional[Tuple[List[Workholding], int]]:
        """What the file holds, or None when there is no file (or one that
        cannot be read)."""
        if not os.path.isfile(self._path):
            return None
        try:
            with open(self._path, "r", encoding="utf-8") as f:
                data = json.load(f)
            items = [_from_dict(d) for d in data.get("workholdings", [])]
            return items, int(data.get("current_id", 0))
        except (OSError, ValueError, KeyError, TypeError) as e:
            log.error("cannot read %s: %s", self._path, e)
            return None

    def save(self, workholdings: Workholdings) -> None:
        if not self._path:
            return   # no INI (a test): kept nowhere
        data = {"current_id": workholdings.current_id,
                "workholdings": [asdict(w) for w in workholdings.items]}
        tmp = self._path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4)
            os.replace(tmp, self._path)
        except OSError as e:
            log.error("cannot write %s: %s", self._path, e)
