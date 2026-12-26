"""The cameras' status (monitoring, floodlight, SD card, power, Wi-Fi), read from homestatus.

Read at setup, every 30 minutes, and soon after a camera's push that is not a
detection (connection, end of recording...): about 2 API calls an hour.
"""

from __future__ import annotations

import logging
import time
from datetime import timedelta
from typing import Any

from aiohttp import ClientError
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from pybticino.exceptions import PyBticinoException

from .const import CAMERA_TYPES, DOMAIN

_LOGGER = logging.getLogger(__name__)

STATUS_INTERVAL = timedelta(minutes=30)
# how long a local address found by ping is trusted
LOCAL_URL_TTL = 300


class CameraStatusCoordinator(DataUpdateCoordinator[dict[str, dict[str, Any]]]):
    """Data: {camera_id: that camera's homestatus module}."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, account: Any, home_id: str, cameras: dict) -> None:
        """Initialize for the cameras of one home."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} status",
            update_interval=STATUS_INTERVAL,
            # several pushes of one alert make one read
            request_refresh_debouncer=Debouncer(hass, _LOGGER, cooldown=10, immediate=False),
        )
        self.account = account
        self.home_id = home_id
        self.cameras = cameras
        # set by a connection / disconnection push, until the next read says otherwise
        self.pushed_online: dict[str, bool] = {}
        # the home's settings for each camera type (homesdata, e.g. "NOC"): notifications per kind
        self.home_settings: dict[str, dict[str, Any]] = {}
        # local address of each camera found by ping: (local_url, when found)
        self._local: dict[str, tuple[str, float]] = {}

    async def _async_update_data(self) -> dict[str, dict[str, Any]]:
        types = sorted({str(c.get("type")) for c in self.cameras.values()} & set(CAMERA_TYPES))
        try:
            response = await self.account.async_get_home_status(self.home_id, device_types=types)
        except PyBticinoException as err:
            raise UpdateFailed(f"Could not read the cameras' status: {err}") from err
        modules = (response or {}).get("body", {}).get("home", {}).get("modules", [])
        self.pushed_online.clear()
        try:
            await self.account.async_update_topology()
        except PyBticinoException as err:
            _LOGGER.debug("Could not read the home's camera settings: %s", err)
        else:
            home = self.account.homes.get(self.home_id)
            raw = getattr(home, "raw_data", None) or {}
            self.home_settings = {t: raw[t] for t in CAMERA_TYPES if isinstance(raw.get(t), dict)}
        return {m["id"]: m for m in modules if m.get("id") in self.cameras}

    async def async_base_url(self, camera_id: str) -> str | None:
        """The camera's local address when it answers on it, its vpn_url otherwise.

        The vpn_url (homestatus) reaches the camera through Netatmo; its /command/ping
        answers the camera's own address on the local network (local_url), which the
        Home + Security app uses when it is at home.
        """
        status = (self.data or {}).get(camera_id, {})
        vpn_url = status.get("vpn_url")
        if not vpn_url:
            return None
        local = self._local.get(camera_id)
        if local and time.monotonic() - local[1] < LOCAL_URL_TTL:
            return local[0]
        if status.get("is_local"):
            session = async_get_clientsession(self.hass)
            try:
                async with session.get(f"{vpn_url}/command/ping", timeout=5) as response:
                    local_url = (await response.json(content_type=None)).get("local_url")
                if local_url:
                    async with session.get(f"{local_url}/command/ping", timeout=3) as response:
                        if response.status == 200:
                            self._local[camera_id] = (local_url, time.monotonic())
                            return local_url
            except Exception as err:  # any failure means: go through Netatmo
                _LOGGER.debug("Local address of %s not reachable: %s", camera_id, err)
        self._local.pop(camera_id, None)
        return vpn_url

    def is_online(self, camera_id: str) -> bool | None:
        """Whether the camera is connected: the last push says so, else the last read."""
        if camera_id in self.pushed_online:
            return self.pushed_online[camera_id]
        status = (self.data or {}).get(camera_id)
        if status is None:
            return None
        if status.get("status") == "disconnected" or status.get("reachable") is False:
            return False
        return bool(status.get("vpn_url")) or status.get("reachable") is True

    async def async_set_home_settings(self, camera_type: str, changes: dict[str, Any]) -> None:
        """Change the home's settings for a camera type, as the app's "Outdoor Cameras" screen does.

        The app sends /api/sethomedata with {"home": {"id": ..., "NOC": {...}}}
        (HomeApi.setHomeData). The whole section goes with the changes applied;
        the settings are read again and the changes must be there.
        """
        section = {**self.home_settings.get(camera_type, {}), **changes}
        payload = {"home": {"id": self.home_id, camera_type: section}}
        try:
            await self.account._async_post_api_request("/api/sethomedata", json_data=payload)
        except PyBticinoException as err:
            raise HomeAssistantError(f"The cloud refused the change: {err}") from err
        applied = await self._async_home_settings_are(camera_type, changes)
        await self.async_refresh()
        if not applied:
            raise HomeAssistantError(f"The cloud did not confirm the change: {changes}")

    async def _async_home_settings_are(self, camera_type: str, changes: dict[str, Any]) -> bool:
        """Read the home's settings again: are the changes there?"""
        try:
            await self.account.async_update_topology()
        except PyBticinoException:
            return False
        home = self.account.homes.get(self.home_id)
        section = (getattr(home, "raw_data", None) or {}).get(camera_type) or {}
        return all(section.get(key) == value for key, value in changes.items())

    async def async_restart(self, camera_id: str) -> None:
        """Restart a camera with the app's command: <vpn_url>/command/remote_reboot?mac=<id>.

        It goes through Netatmo, as in the app. The addresses given to third-party
        apps (.../restricted/...) refuse it with a 403. The address is a secret: it
        stays out of the errors.
        """
        vpn_url = (self.data or {}).get(camera_id, {}).get("vpn_url")
        if not vpn_url:
            raise HomeAssistantError("The camera is not reachable through Netatmo")
        session = async_get_clientsession(self.hass)
        try:
            async with session.get(
                f"{vpn_url}/command/remote_reboot", params={"mac": camera_id}, timeout=30
            ) as response:
                status = response.status
        except (ClientError, TimeoutError) as err:
            raise HomeAssistantError(f"The camera did not answer the restart: {type(err).__name__}") from None
        if status >= 400:
            raise HomeAssistantError(f"The camera refused the restart: HTTP {status}")

    async def async_set_state(self, camera_id: str, state: dict[str, Any]) -> None:
        """Send a state change to a camera (setstate), then read the status again."""
        await self.account.async_set_module_state(self.home_id, camera_id, state)
        # read at once: a delayed read left the old value on screen for seconds
        await self.async_refresh()
