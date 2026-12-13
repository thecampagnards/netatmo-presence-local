"""Binary sensors: detections from the event log, and floodlight feedback."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import NetatmoPresenceConfigEntry
from .const import CAP_EVENTS, CAP_SNAPSHOT
from .coordinator import LightData, PresenceData
from .entity import NetatmoLightFeedbackEntity, NetatmoPresenceEntity
from .helpers import floodlight_lit, is_night_vision

# The camera is polled, so a detection is reported for a short window after
# its event timestamp. Kept comfortably above the poll interval so an event
# cannot slip between two polls unnoticed.
DETECTION_WINDOW = 90


@dataclass(frozen=True, kw_only=True)
class NetatmoDetectionDescription(BinarySensorEntityDescription):
    """Describes a detection sensor backed by one or more event types."""

    event_types: tuple[str, ...]


DETECTIONS: tuple[NetatmoDetectionDescription, ...] = (
    NetatmoDetectionDescription(
        key="motion",
        translation_key="motion",
        device_class=BinarySensorDeviceClass.MOTION,
        event_types=("movement", "motion"),
    ),
    NetatmoDetectionDescription(
        key="person",
        translation_key="person",
        device_class=BinarySensorDeviceClass.OCCUPANCY,
        event_types=("human", "person"),
    ),
    NetatmoDetectionDescription(
        key="vehicle",
        translation_key="vehicle",
        device_class=BinarySensorDeviceClass.MOTION,
        event_types=("vehicle", "car"),
    ),
    NetatmoDetectionDescription(
        key="animal",
        translation_key="animal",
        device_class=BinarySensorDeviceClass.MOTION,
        event_types=("animal",),
    ),
)


@dataclass(frozen=True, kw_only=True)
class NetatmoLightFeedbackDescription(BinarySensorEntityDescription):
    """Describes a sensor read off the snapshot analysis."""

    value_fn: Callable[[LightData, PresenceData], bool | None]


def _night_vision(light: LightData, data: PresenceData) -> bool | None:
    """Return whether the camera films in infrared."""
    if light.saturation is None:
        # Snapshots are only analysed after sunset; by day it films in colour.
        if light.sun_elevation is not None and light.sun_elevation >= 0:
            return False
        return None
    return is_night_vision(light.saturation)


LIGHT_FEEDBACK: tuple[NetatmoLightFeedbackDescription, ...] = (
    NetatmoLightFeedbackDescription(
        key="floodlight_lit",
        translation_key="floodlight_lit",
        device_class=BinarySensorDeviceClass.LIGHT,
        value_fn=lambda light, data: floodlight_lit(
            light.saturation, light.sun_elevation, data.floodlight_mode
        ),
    ),
    NetatmoLightFeedbackDescription(
        key="night_vision",
        translation_key="night_vision",
        value_fn=_night_vision,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NetatmoPresenceConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the detection and floodlight feedback sensors."""
    coordinator = entry.runtime_data
    entities: list[BinarySensorEntity] = []
    if coordinator.supports(CAP_EVENTS):
        entities.extend(
            NetatmoDetectionSensor(coordinator, description)
            for description in DETECTIONS
        )
    if coordinator.supports(CAP_SNAPSHOT) and coordinator.light is not None:
        entities.extend(
            NetatmoLightFeedbackSensor(coordinator, description)
            for description in LIGHT_FEEDBACK
        )
    async_add_entities(entities)


class NetatmoDetectionSensor(NetatmoPresenceEntity, BinarySensorEntity):
    """On while the camera reported a matching event very recently."""

    entity_description: NetatmoDetectionDescription

    def __init__(self, coordinator, description: NetatmoDetectionDescription) -> None:
        """Initialise the detection sensor."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool:
        """Return whether a matching event happened within the window."""
        return _recent(self.data, self.entity_description.event_types)


class NetatmoLightFeedbackSensor(NetatmoLightFeedbackEntity, BinarySensorEntity):
    """A state read off the picture rather than reported by the camera."""

    entity_description: NetatmoLightFeedbackDescription

    def __init__(
        self, coordinator, description: NetatmoLightFeedbackDescription
    ) -> None:
        """Initialise the feedback sensor."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        """Return the state derived from the last analysed snapshot."""
        return self.entity_description.value_fn(self.light_data, self.data)


def _recent(data: PresenceData, event_types: tuple[str, ...]) -> bool:
    """Return True when an event of one of ``event_types`` is fresh enough."""
    cutoff = time.time() - DETECTION_WINDOW
    for event in data.events:
        timestamp = event.get("time")
        if not isinstance(timestamp, int | float) or timestamp < cutoff:
            # Events are sorted newest first, so the rest is older still.
            break
        if str(event.get("type", "")).lower() in event_types:
            return True
    return False
