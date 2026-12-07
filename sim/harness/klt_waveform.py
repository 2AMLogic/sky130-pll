"""Read the variable names and sample rows from a klt waveform artifact."""

from __future__ import annotations

import json
from pathlib import Path


class WaveformRowError(ValueError):
    """A decoded sample has the wrong number of columns."""


def read_klt_waveform(path: str | Path) -> tuple[list[str], list[list]]:
    """Return names in file order and rows with one column per variable."""
    wave = json.loads(Path(path).read_text())
    if (not isinstance(wave, dict) or not isinstance(wave.get("variables"), list)
            or not isinstance(wave.get("points"), list)):
        raise ValueError(f"{path}: expected variables and points arrays")
    names = [var["name"] for var in wave["variables"]]
    points = wave["points"]
    width = len(names)
    for row, point in enumerate(points, start=1):
        actual = len(point) if isinstance(point, list) else "a non-array sample"
        if actual != width:
            raise WaveformRowError(
                f"{path}: row {row}: expected {width} columns, got {actual}"
            )
    return names, points
