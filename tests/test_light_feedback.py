"""Tests for reading the floodlight's actual state off the picture."""

from __future__ import annotations

import importlib.util
import io
import unittest

from _loader import load

helpers = load("helpers")
const = load("const")

HAS_PILLOW = importlib.util.find_spec("PIL") is not None

# Readings taken on a real Presence: infrared frames, headlights included, all
# measured 0.0-0.1; frames lit by the floodlight measured 210-236.
INFRARED = 0.0
LIT = 221.0
DEEP_NIGHT = -20.0
TWILIGHT = -3.0
DAYTIME = 25.0


class ShouldSampleTest(unittest.TestCase):
    """Snapshots are only analysed once the sun has set."""

    def test_not_by_day(self):
        self.assertFalse(helpers.should_sample_light(DAYTIME))

    def test_from_sunset(self):
        self.assertTrue(helpers.should_sample_light(TWILIGHT))
        self.assertTrue(helpers.should_sample_light(DEEP_NIGHT))

    def test_always_without_a_sun_entity(self):
        self.assertTrue(helpers.should_sample_light(None))


class NightVisionTest(unittest.TestCase):
    """A grey picture is infrared, a colourful one is not."""

    def test_infrared_frame(self):
        self.assertTrue(helpers.is_night_vision(INFRARED))

    def test_colour_frame(self):
        self.assertFalse(helpers.is_night_vision(LIT))

    def test_threshold_is_inclusive(self):
        threshold = const.NIGHT_VISION_MAX_SATURATION
        self.assertTrue(helpers.is_night_vision(threshold))
        self.assertFalse(helpers.is_night_vision(threshold + 1))

    def test_no_reading_is_unknown(self):
        self.assertIsNone(helpers.is_night_vision(None))


class FloodlightLitTest(unittest.TestCase):
    """Colour at night means the lamp is on; by day it means nothing."""

    def test_colour_in_the_dark_is_the_lamp(self):
        self.assertTrue(helpers.floodlight_lit(LIT, DEEP_NIGHT, "auto"))

    def test_infrared_in_the_dark_is_off(self):
        self.assertFalse(helpers.floodlight_lit(INFRARED, DEEP_NIGHT, "auto"))

    def test_a_forced_on_lamp_reads_the_same(self):
        self.assertTrue(helpers.floodlight_lit(LIT, DEEP_NIGHT, "on"))

    def test_colour_at_twilight_is_daylight_not_the_lamp(self):
        self.assertFalse(helpers.floodlight_lit(LIT, TWILIGHT, "auto"))

    def test_by_day_it_is_off(self):
        self.assertFalse(helpers.floodlight_lit(None, DAYTIME, "auto"))

    def test_a_disabled_floodlight_is_off_whatever_the_picture(self):
        self.assertFalse(helpers.floodlight_lit(LIT, DEEP_NIGHT, "off"))

    def test_without_a_sun_entity_it_cannot_tell(self):
        self.assertIsNone(helpers.floodlight_lit(LIT, None, "auto"))

    def test_without_a_reading_at_night_it_cannot_tell(self):
        self.assertIsNone(helpers.floodlight_lit(None, DEEP_NIGHT, "auto"))


@unittest.skipUnless(HAS_PILLOW, "Pillow is a Home Assistant dependency, not ours")
class SnapshotSaturationTest(unittest.TestCase):
    """The JPEG analysis separates infrared frames from lit ones."""

    @staticmethod
    def _jpeg(colour: tuple[int, int, int], spot: tuple[int, int, int]) -> bytes:
        from PIL import Image, ImageDraw

        image = Image.new("RGB", (1280, 720), colour)
        # A brighter area, like the lit ground in front of the camera.
        ImageDraw.Draw(image).rectangle((400, 300, 900, 700), fill=spot)
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=85)
        return buffer.getvalue()

    def setUp(self) -> None:
        self.imaging = load("imaging")

    def test_an_infrared_frame_is_grey(self):
        saturation = self.imaging.snapshot_saturation(
            self._jpeg((20, 20, 20), (140, 140, 140))
        )
        self.assertTrue(helpers.is_night_vision(saturation))

    def test_a_frame_lit_by_the_floodlight_is_colourful(self):
        # Warm floodlight on dark surroundings, as the camera films it.
        saturation = self.imaging.snapshot_saturation(
            self._jpeg((25, 18, 2), (190, 150, 40))
        )
        self.assertFalse(helpers.is_night_vision(saturation))

    def test_a_broken_snapshot_raises(self):
        with self.assertRaises(OSError):
            self.imaging.snapshot_saturation(b"not a jpeg")


if __name__ == "__main__":
    unittest.main()
