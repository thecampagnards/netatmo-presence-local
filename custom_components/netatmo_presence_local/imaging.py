"""Snapshot analysis for floodlight feedback.

Kept apart from the pure helpers because it needs Pillow, which Home Assistant
ships as a core dependency but the stdlib-only test suite does not have.
"""

from __future__ import annotations

import io

from PIL import Image, ImageStat

from .const import SATURATION_SAMPLE_SIZE


def snapshot_saturation(jpeg: bytes) -> float:
    """Return the mean HSV saturation (0-255) of a JPEG snapshot.

    The JPEG is decoded straight at a reduced scale (``draft``), so a 720p
    frame costs a few tens of milliseconds. Blocking: run it in an executor.
    """
    with Image.open(io.BytesIO(jpeg)) as image:
        image.draft("RGB", SATURATION_SAMPLE_SIZE)
        rgb = image.convert("RGB")
    rgb.thumbnail(SATURATION_SAMPLE_SIZE)
    return float(ImageStat.Stat(rgb.convert("HSV")).mean[1])
