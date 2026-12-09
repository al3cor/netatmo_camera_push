"""One image entity per camera: the snapshot of its last detection."""

from __future__ import annotations

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import NetatmoCameraPushEntry
from .const import SIGNAL_DETECTION
from .entity import camera_device
from .hub import Detection


async def async_setup_entry(
    hass: HomeAssistant, entry: NetatmoCameraPushEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Add the last-detection image of each camera."""
    async_add_entities(
        LastDetectionImage(
            hass,
            entry.entry_id,
            camera_id,
            camera,
            entry.runtime_data.status.data.get(camera_id),
            entry.runtime_data.hub.last.get(camera_id),
        )
        for camera_id, camera in entry.runtime_data.cameras.items()
    )


class LastDetectionImage(ImageEntity):
    """The snapshot of the camera's last detection, kept in memory (its URL expires)."""

    _attr_has_entity_name = True
    _attr_translation_key = "last_detection"
    _attr_content_type = "image/jpeg"
    _attr_should_poll = False

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        camera_id: str,
        camera: dict,
        status: dict | None = None,
        last: Detection | None = None,
    ) -> None:
        """Initialize the image of one camera."""
        super().__init__(hass)
        self._entry_id = entry_id
        self._camera_id = camera_id
        self._snapshot: bytes | None = None
        self._attr_unique_id = f"{camera_id}_last_detection"
        self._attr_device_info = camera_device(camera_id, camera, status)
        if last is not None and last.snapshot is not None:
            self._show(last)

    async def async_added_to_hass(self) -> None:
        """Listen to the camera's detections."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_DETECTION.format(entry_id=self._entry_id, camera_id=self._camera_id),
                self._async_detected,
            )
        )

    def _show(self, detection: Detection) -> None:
        self._snapshot = detection.snapshot
        self._attr_image_last_updated = detection.time
        self._attr_extra_state_attributes = {"detection": detection.kind}

    @callback
    def _async_detected(self, detection: Detection) -> None:
        if detection.snapshot is None:
            return
        self._show(detection)
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        """No picture yet shows as unavailable, not as a broken image."""
        return self._snapshot is not None

    async def async_image(self) -> bytes | None:
        """Return the last snapshot."""
        return self._snapshot
