"""One event entity per camera: what it saw (person, vehicle, animal, movement)."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import NetatmoCameraPushEntry
from .const import DETECTION_TYPES, SIGNAL_DETECTION, SIGNAL_RECORDING, SIGNAL_TIMELAPSE
from .entity import camera_device
from .hub import Detection


async def async_setup_entry(
    hass: HomeAssistant, entry: NetatmoCameraPushEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Add the detection and recording events of each camera."""
    entities: list[EventEntity] = []
    for camera_id, camera in entry.runtime_data.cameras.items():
        status = entry.runtime_data.status.data.get(camera_id)
        entities.append(CameraDetectionEvent(entry.entry_id, camera_id, camera, status))
        entities.append(RecordingEvent(entry.entry_id, camera_id, camera, status))
    async_add_entities(entities)


class CameraDetectionEvent(EventEntity):
    """Fires once for each detection of the camera."""

    _attr_has_entity_name = True
    _attr_translation_key = "detection"
    _attr_event_types = DETECTION_TYPES
    _attr_should_poll = False

    def __init__(self, entry_id: str, camera_id: str, camera: dict, status: dict | None = None) -> None:
        """Initialize the event of one camera."""
        self._entry_id = entry_id
        self._camera_id = camera_id
        self._attr_unique_id = f"{camera_id}_detection"
        self._attr_device_info = camera_device(camera_id, camera, status)

    async def async_added_to_hass(self) -> None:
        """Listen to the camera's detections."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_DETECTION.format(entry_id=self._entry_id, camera_id=self._camera_id),
                self._async_detected,
            )
        )

    @callback
    def _async_detected(self, detection: Detection) -> None:
        self._trigger_event(detection.kind, {"message": detection.message, "event_id": detection.event_id})
        self.async_write_ha_state()


class RecordingEvent(EventEntity):
    """Fires when the camera has finished a recording (NOC-end_recording): the video is on the SD card.

    Also when a timelapse asked with the Timelapse button is saved, or has failed.
    """

    _attr_has_entity_name = True
    _attr_translation_key = "recording"
    _attr_should_poll = False

    def __init__(self, entry_id: str, camera_id: str, camera: dict, status: dict | None = None) -> None:
        """Initialize the recording event of one camera."""
        self._attr_event_types = ["recording_ended", "timelapse_ready", "timelapse_failed"]
        self._entry_id = entry_id
        self._camera_id = camera_id
        self._attr_unique_id = f"{camera_id}_recording"
        self._attr_device_info = camera_device(camera_id, camera, status)

    async def async_added_to_hass(self) -> None:
        """Listen to the camera's recordings."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_RECORDING.format(entry_id=self._entry_id, camera_id=self._camera_id),
                self._async_recorded,
            )
        )
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_TIMELAPSE.format(entry_id=self._entry_id, camera_id=self._camera_id),
                self._async_timelapse,
            )
        )

    @callback
    def _async_recorded(self, data: dict) -> None:
        self._trigger_event("recording_ended")
        self.async_write_ha_state()

    @callback
    def _async_timelapse(self, data: dict) -> None:
        self._trigger_event(data["event_type"], {k: v for k, v in data.items() if k != "event_type"})
        self.async_write_ha_state()
