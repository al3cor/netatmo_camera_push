"""The cameras' buttons: read the settings again, make a timelapse, restart.

A change made in the app sends no push: without the refresh, Home Assistant sees
it at the next read, within 30 minutes.
"""

from __future__ import annotations

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import NetatmoCameraPushEntry
from .const import DOMAIN
from .entity import CameraStatusEntity
from .timelapse import async_make_timelapse


async def async_setup_entry(
    hass: HomeAssistant, entry: NetatmoCameraPushEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Add the refresh button of each camera."""
    status = entry.runtime_data.status
    async_add_entities(
        button
        for camera_id in status.cameras
        for button in (
            RefreshButton(status, camera_id),
            TimelapseButton(status, camera_id),
            RestartButton(status, camera_id),
        )
    )


class RefreshButton(CameraStatusEntity, ButtonEntity):
    """Read again what the app may have changed."""

    _attr_translation_key = "refresh"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, camera_id: str) -> None:
        """Initialize for one camera."""
        super().__init__(coordinator, camera_id, "refresh")

    @property
    def available(self) -> bool:
        """Always available: it is how to recover a failed read too."""
        return True

    async def async_press(self) -> None:
        """Read now."""
        await self.coordinator.async_refresh()


class TimelapseButton(CameraStatusEntity, ButtonEntity):
    """Make the timelapse of the last 24 hours (it runs in the background, the Recording event says when ready)."""

    _attr_translation_key = "timelapse"

    def __init__(self, coordinator, camera_id: str) -> None:
        """Initialize for one camera."""
        super().__init__(coordinator, camera_id, "timelapse")
        self._running = False

    @property
    def available(self) -> bool:
        """Available while the camera is online and reachable through Netatmo."""
        return super().available and bool(self.status.get("vpn_url")) and self.coordinator.is_online(self._camera_id)

    @property
    def extra_state_attributes(self) -> dict:
        """Whether a timelapse is being made."""
        return {"in_progress": self._running}

    async def async_press(self) -> None:
        """Start making the timelapse."""
        if self._running:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="timelapse_running")
        self._running = True
        self.async_write_ha_state()
        self.coordinator.config_entry.async_create_background_task(
            self.hass, self._async_make(), f"timelapse {self._camera_id}"
        )

    async def _async_make(self) -> None:
        try:
            await async_make_timelapse(
                self.hass,
                self.coordinator,
                self.coordinator.config_entry.entry_id,
                self._camera_id,
                self.coordinator.cameras[self._camera_id].get("name") or self._camera_id,
            )
        finally:
            self._running = False
            self.async_write_ha_state()


class RestartButton(CameraStatusEntity, ButtonEntity):
    """Restart the camera, as the app's "Restart" does."""

    _attr_device_class = ButtonDeviceClass.RESTART
    _attr_translation_key = "restart"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, camera_id: str) -> None:
        """Initialize for one camera."""
        super().__init__(coordinator, camera_id, "restart")

    @property
    def available(self) -> bool:
        """Available while the camera is online and reachable through Netatmo."""
        return super().available and bool(self.status.get("vpn_url")) and self.coordinator.is_online(self._camera_id)

    async def async_press(self) -> None:
        """Restart the camera."""
        await self.coordinator.async_restart(self._camera_id)
