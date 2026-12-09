"""Netatmo Cameras (push): detections of the Netatmo cameras of a home, through the app's push socket.

The Netatmo account's push socket (the one the Home + Security app uses)
carries every alert of the home's cameras: person, vehicle, animal, movement,
with a snapshot. This integration listens to it, so it needs no webhook and no
external URL, and makes no periodic API call: the home is read once at setup.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from pybticino import AsyncAccount, AuthHandler, WebsocketClient
from pybticino.exceptions import AuthError, PyBticinoException

from .const import CAMERA_TYPES, CONF_HOME_ID, CONF_INITIAL_TOKENS, DOMAIN, TOKEN_STORAGE_VERSION
from .coordinator import CameraStatusCoordinator
from .hub import PushHub

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CAMERA,
    Platform.EVENT,
    Platform.IMAGE,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TIME,
]


@dataclass
class RuntimeData:
    """What the platforms of an entry share."""

    hub: PushHub
    status: CameraStatusCoordinator
    cameras: dict[str, dict[str, Any]]
    push: WebsocketClient
    tasks: list[asyncio.Task] = field(default_factory=list)


type NetatmoCameraPushEntry = ConfigEntry[RuntimeData]


async def async_setup_entry(hass: HomeAssistant, entry: NetatmoCameraPushEntry) -> bool:
    """Log in, find the home's cameras and listen to the push socket.

    The tokens are kept in storage and reused: a login with the password, which
    Netatmo reports to the account owner by email, happens only the first time
    or when the refresh token is refused.
    """
    token_store = _token_store(hass, entry)

    async def _save_tokens(tokens: dict) -> None:
        await token_store.async_save(tokens)

    auth = AuthHandler(
        username=entry.data[CONF_USERNAME],
        password=entry.data[CONF_PASSWORD],
        session=async_get_clientsession(hass),
        token_callback=_save_tokens,
    )
    saved = await token_store.async_load() or entry.data.get(CONF_INITIAL_TOKENS)
    if saved and saved.get("access_token") and saved.get("refresh_token"):
        auth.set_tokens(
            access_token=saved["access_token"],
            refresh_token=saved["refresh_token"],
            expires_at=saved.get("expires_at"),
        )
        if CONF_INITIAL_TOKENS in entry.data:
            await token_store.async_save(saved)
            hass.config_entries.async_update_entry(
                entry, data={k: v for k, v in entry.data.items() if k != CONF_INITIAL_TOKENS}
            )
    account = AsyncAccount(auth)
    try:
        await auth.get_access_token()
        await account.async_update_topology()
    except AuthError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except PyBticinoException as err:
        raise ConfigEntryNotReady(str(err)) from err

    home = account.homes.get(entry.data[CONF_HOME_ID])
    if home is None:
        raise ConfigEntryNotReady("The home is not in the account any more")
    cameras = {
        module.id: dict(module.raw_data or {}, name=module.name)
        for module in home.modules
        if str((module.raw_data or {}).get("type", "")) in CAMERA_TYPES
    }
    if _LOGGER.isEnabledFor(logging.DEBUG):
        # what homesdata says of each camera (settings included), without the addresses that carry a key
        for camera_id, camera in cameras.items():
            _LOGGER.debug(
                "Camera %s in homesdata: %s",
                camera_id,
                {k: ("<url>" if isinstance(v, str) and v.startswith("http") else v) for k, v in camera.items()},
            )
        home_raw = getattr(home, "raw_data", None) or {}
        _LOGGER.debug("Home settings in homesdata: %s", sorted(k for k in home_raw if k not in ("modules", "rooms")))
        for key in (*CAMERA_TYPES, "smart_notifs", "gone_after", "share_info"):
            if key in home_raw:
                _LOGGER.debug("Home setting %s: %s", key, home_raw[key])

    status = CameraStatusCoordinator(hass, entry, account, home.id, cameras)
    await status.async_config_entry_first_refresh()
    hub = PushHub(hass, entry.entry_id, home.id, cameras, on_status_push=status)
    await hub.async_load_last_detections(account)
    push = WebsocketClient(auth_handler=auth, message_callback=hub.async_handle_push)
    entry.runtime_data = RuntimeData(hub=hub, status=status, cameras=cameras, push=push)

    _remove_obsolete_entities(hass, entry, cameras)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _remove_obsolete_devices(hass, entry, cameras)
    # run_forever reconnects on its own when the socket drops
    entry.runtime_data.tasks.append(
        entry.async_create_background_task(hass, push.run_forever(), f"netatmo_camera_push {entry.entry_id}")
    )
    _LOGGER.info("Listening to %d Netatmo camera(s) of %s", len(cameras), home.name)
    return True


# Entities of earlier versions: (domain, unique_id suffix). The rules moved from the camera's configs to
# the home's settings with the app's choices, and the range sensor became a switch and two times.
OBSOLETE_ENTITIES = (
    *(("select", f"_record_{kind}") for kind in ("humans", "vehicles", "animals", "movements")),
    *(("sensor", f"_notify_{kind}") for kind in ("humans", "vehicles", "animals", "movements")),
    *(("sensor", f"_action_{kind}") for kind in ("humans", "vehicles", "animals", "movements")),
    ("sensor", "_notification_range"),
)


def _remove_obsolete_devices(hass: HomeAssistant, entry: ConfigEntry, cameras: dict[str, Any]) -> None:
    """Remove the "Automatic detection" sub-device of an earlier version, once its rules are back on the camera."""
    devices = dr.async_get(hass)
    entities = er.async_get(hass)
    find_child = getattr(devices, "async_get_child_device_by_identifier", None)
    for camera_id in cameras:
        identifier = (DOMAIN, f"{camera_id}_detection_rules")
        device = find_child(identifier, entry.entry_id) if find_child else None
        if device is None:
            device = devices.async_get_device_by_identifier(identifier, entry.entry_id)
        if device is not None and not er.async_entries_for_device(entities, device.id):
            devices.async_remove_device(device.id)


def _remove_obsolete_entities(hass: HomeAssistant, entry: ConfigEntry, cameras: dict[str, Any]) -> None:
    """Remove from the registry what earlier versions created and this one no longer does."""
    registry = er.async_get(hass)
    for camera_id in cameras:
        for domain, suffix in OBSOLETE_ENTITIES:
            if entity_id := registry.async_get_entity_id(domain, DOMAIN, f"{camera_id}{suffix}"):
                registry.async_remove(entity_id)


def _token_store(hass: HomeAssistant, entry: ConfigEntry) -> Store[dict[str, Any]]:
    return Store(hass, TOKEN_STORAGE_VERSION, f"{DOMAIN}.tokens.{entry.entry_id}", private=True)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Forget the stored tokens when the entry is removed."""
    await _token_store(hass, entry).async_remove()


async def async_unload_entry(hass: HomeAssistant, entry: NetatmoCameraPushEntry) -> bool:
    """Stop listening."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.push.disconnect()
        for task in entry.runtime_data.tasks:
            task.cancel()
    return unloaded
