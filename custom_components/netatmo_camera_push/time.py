"""The notification range of the cameras of a type: from and to (seconds from midnight in the cloud)."""

from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import NetatmoCameraPushEntry
from .entity import CameraStatusEntity

RANGE_FIELDS = {"notifications_from": "notification_begin", "notifications_to": "notification_end"}


async def async_setup_entry(
    hass: HomeAssistant, entry: NetatmoCameraPushEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Add the from and to times of each camera whose type has a notification range."""
    status = entry.runtime_data.status
    entities = []
    for camera_id, camera in status.cameras.items():
        if "notification_begin" in status.home_settings.get(str(camera.get("type")), {}):
            entities.extend(NotificationTime(status, camera_id, key) for key in RANGE_FIELDS)
    async_add_entities(entities)


class NotificationTime(CameraStatusEntity, TimeEntity):
    """From or to: the notifications are sent between the two (00:00 - 00:00 is all day)."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, camera_id: str, key: str) -> None:
        """Initialize for one camera and one end of the range."""
        super().__init__(coordinator, camera_id, key)
        self._field = RANGE_FIELDS[key]
        self._type = str(coordinator.cameras[camera_id].get("type"))
        self._attr_translation_key = key

    @property
    def native_value(self) -> time | None:
        """The time of day."""
        seconds = self.coordinator.home_settings.get(self._type, {}).get(self._field)
        if not isinstance(seconds, int):
            return None
        return time(seconds // 3600 % 24, seconds % 3600 // 60)

    async def async_set_value(self, value: time) -> None:
        """Set the time."""
        await self.coordinator.async_set_home_settings(self._type, {self._field: value.hour * 3600 + value.minute * 60})
