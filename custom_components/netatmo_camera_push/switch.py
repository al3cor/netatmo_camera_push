"""Monitoring (surveillance) of each camera."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import NetatmoCameraPushEntry
from .entity import CameraStatusEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: NetatmoCameraPushEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Add the monitoring switch of each camera."""
    status = entry.runtime_data.status
    entities: list[SwitchEntity] = [MonitoringSwitch(status, camera_id) for camera_id in status.cameras]
    for camera_id, camera in status.cameras.items():
        if "notification_begin" in status.home_settings.get(str(camera.get("type")), {}):
            entities.append(AllDayNotificationsSwitch(status, camera_id))
    async_add_entities(entities)


class MonitoringSwitch(CameraStatusEntity, SwitchEntity):
    """The camera watches and records (on) or is off."""

    _attr_translation_key = "monitoring"

    def __init__(self, coordinator, camera_id: str) -> None:
        """Initialize for one camera."""
        super().__init__(coordinator, camera_id, "monitoring")

    @property
    def is_on(self) -> bool | None:
        """Monitoring as the cloud reports it."""
        value = self.status.get("monitoring")
        return None if value is None else value == "on"

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Switch monitoring on."""
        await self.coordinator.async_set_state(self._camera_id, {"monitoring": "on"})

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch monitoring off."""
        await self.coordinator.async_set_state(self._camera_id, {"monitoring": "off"})


# The range a switched-off "all day" starts from (seconds from midnight), to be adjusted.
DEFAULT_RANGE = (8 * 3600, 22 * 3600)


class AllDayNotificationsSwitch(CameraStatusEntity, SwitchEntity):
    """The app's "All day": notifications at any time (begin and end at 0) or within a range."""

    _attr_translation_key = "notifications_all_day"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, camera_id: str) -> None:
        """Initialize for one camera."""
        super().__init__(coordinator, camera_id, "notifications_all_day")
        self._type = str(coordinator.cameras[camera_id].get("type"))

    @property
    def _settings(self) -> dict:
        return self.coordinator.home_settings.get(self._type, {})

    @property
    def is_on(self) -> bool | None:
        """All day when begin and end are both 0."""
        begin, end = self._settings.get("notification_begin"), self._settings.get("notification_end")
        return None if begin is None or end is None else begin == 0 and end == 0

    @property
    def extra_state_attributes(self) -> dict:
        """The range as the cloud keeps it. enable_notification_range "empty" is the app's "only when
        nobody is home" (hidden by the app when the home has no presence feature)."""
        settings = self._settings
        return {
            "only_when_nobody_home": settings.get("enable_notification_range") == "empty",
            **{k: settings.get(k) for k in ("enable_notification_range", "notification_begin", "notification_end")},
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Notifications all day."""
        await self.coordinator.async_set_home_settings(self._type, {"notification_begin": 0, "notification_end": 0})

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Notifications within a range: 08:00 - 22:00 to start with."""
        begin, end = DEFAULT_RANGE
        await self.coordinator.async_set_home_settings(
            self._type, {"notification_begin": begin, "notification_end": end}
        )
