"""Whether each camera is online."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import NetatmoCameraPushEntry
from .entity import CameraStatusEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: NetatmoCameraPushEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Add the connectivity sensor of each camera."""
    status = entry.runtime_data.status
    async_add_entities(OnlineSensor(status, camera_id) for camera_id in status.cameras)


class OnlineSensor(CameraStatusEntity, BinarySensorEntity):
    """Connected to the Netatmo cloud."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, camera_id: str) -> None:
        """Initialize for one camera."""
        super().__init__(coordinator, camera_id, "online")

    @property
    def available(self) -> bool:
        """Known as soon as a push or a read says something."""
        return self.coordinator.is_online(self._camera_id) is not None

    @property
    def is_on(self) -> bool | None:
        """Online."""
        return self.coordinator.is_online(self._camera_id)
