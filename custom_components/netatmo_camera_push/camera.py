"""Live video of each camera: HLS from the camera itself on the local network, through Netatmo otherwise.

The stream and the snapshot are read from the camera's local address when it
answers, from its vpn_url otherwise (CameraStatusCoordinator.async_base_url).
"""

from __future__ import annotations

import logging

from homeassistant.components.camera import Camera, CameraEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import NetatmoCameraPushEntry
from .entity import CameraStatusEntity

_LOGGER = logging.getLogger(__name__)

STREAM_PATH = "/live/files/high/index.m3u8"
SNAPSHOT_PATH = "/live/snapshot_720.jpg"


async def async_setup_entry(
    hass: HomeAssistant, entry: NetatmoCameraPushEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Add the live camera of each camera."""
    status = entry.runtime_data.status
    async_add_entities(LiveCamera(status, camera_id) for camera_id in status.cameras)


class LiveCamera(CameraStatusEntity, Camera):
    """The camera's live video."""

    _attr_translation_key = "live"
    _attr_supported_features = CameraEntityFeature.STREAM

    def __init__(self, coordinator, camera_id: str) -> None:
        """Initialize for one camera."""
        CameraStatusEntity.__init__(self, coordinator, camera_id, "live")
        Camera.__init__(self)

    @property
    def available(self) -> bool:
        """Available while the camera is online and reachable through Netatmo."""
        return super().available and bool(self.status.get("vpn_url")) and self.coordinator.is_online(self._camera_id)

    @property
    def is_on(self) -> bool:
        """The camera films while monitoring is on."""
        return self.status.get("monitoring") != "off"

    async def _async_base_url(self) -> str | None:
        return await self.coordinator.async_base_url(self._camera_id)

    async def stream_source(self) -> str | None:
        """The HLS stream."""
        base = await self._async_base_url()
        return f"{base}{STREAM_PATH}" if base else None

    async def async_camera_image(self, width: int | None = None, height: int | None = None) -> bytes | None:
        """A picture from the camera now."""
        base = await self._async_base_url()
        if not base:
            return None
        try:
            async with async_get_clientsession(self.hass).get(f"{base}{SNAPSHOT_PATH}", timeout=10) as response:
                if response.status == 200:
                    return await response.read()
        except Exception as err:
            _LOGGER.debug("Snapshot of %s failed: %s", self._camera_id, err)
        return None
