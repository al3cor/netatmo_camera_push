"""Turns the push socket's camera alerts into detections for the entities."""

from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .const import DETECTION_TYPES, RECENT_PUSHES, SIGNAL_DETECTION, SIGNAL_RECORDING

_LOGGER = logging.getLogger(__name__)


@dataclass
class Detection:
    """One thing a camera saw."""

    camera_id: str
    kind: str
    time: datetime
    message: str | None
    snapshot: bytes | None
    event_id: str | None


class PushHub:
    """Receives every push of the account and keeps the detections of this home's cameras."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        home_id: str,
        cameras: dict[str, Any],
        on_status_push: Any = None,
    ) -> None:
        """Start with no detection; on_status_push is the status coordinator to refresh."""
        self._hass = hass
        self._entry_id = entry_id
        self._home_id = home_id
        self._cameras = cameras
        self._seen: deque[tuple[str, str]] = deque(maxlen=RECENT_PUSHES)
        self.last: dict[str, Detection] = {}
        self._status = on_status_push

    async def async_handle_push(self, message: dict[str, Any]) -> None:
        """Handle one message of the push socket."""
        params = message.get("extra_params") or {}
        camera_id = params.get("camera_id") or params.get("device_id")
        kind = params.get("event_type")
        # the socket belongs to the account: other homes and other devices go by
        if params.get("home_id") != self._home_id or camera_id not in self._cameras:
            return
        if kind == "end_recording":
            async_dispatcher_send(
                self._hass,
                SIGNAL_RECORDING.format(entry_id=self._entry_id, camera_id=camera_id),
                {"time": params.get("timestamp")},
            )
        if kind not in DETECTION_TYPES:
            # connection, end of recording, monitoring...: the status may have changed
            _LOGGER.debug("Push %s of camera %s is not a detection", message.get("push_type"), camera_id)
            if self._status is not None:
                if kind in ("connection", "disconnection"):
                    self._status.pushed_online[camera_id] = kind == "connection"
                    self._status.async_update_listeners()
                await self._status.async_request_refresh()
            return
        key = (str(params.get("event_id")), str(params.get("subevent_id") or kind))
        if key in self._seen:
            return  # the same alert again
        self._seen.append(key)

        snapshot = await self._async_download(params.get("snapshot_url"))
        timestamp = params.get("timestamp")
        detection = Detection(
            camera_id=camera_id,
            kind=kind,
            time=datetime.fromtimestamp(timestamp, UTC) if isinstance(timestamp, int) else datetime.now(UTC),
            message=message.get("alert"),
            snapshot=snapshot,
            event_id=params.get("event_id"),
        )
        self.last[camera_id] = detection
        async_dispatcher_send(
            self._hass, SIGNAL_DETECTION.format(entry_id=self._entry_id, camera_id=camera_id), detection
        )

    async def async_load_last_detections(self, account: Any) -> None:
        """Start from the last detection of each camera kept by the cloud (one getevents at setup).

        The image entities hold their snapshot in memory: without this, every
        restart showed no picture until the next detection.
        """
        try:
            response = await account.async_get_events(self._home_id, size=30)
        except Exception as err:
            _LOGGER.debug("Could not read the last detections: %s", err)
            return
        for event in (response or {}).get("body", {}).get("home", {}).get("events", []):
            camera_id = event.get("module_id")
            if camera_id not in self._cameras or camera_id in self.last:
                continue
            for sub in event.get("subevents") or []:
                url = (sub.get("snapshot") or {}).get("url")
                if sub.get("type") in DETECTION_TYPES and url:
                    snapshot = await self._async_download(url)
                    if snapshot is None:
                        continue
                    when = sub.get("time") or event.get("time")
                    self.last[camera_id] = Detection(
                        camera_id=camera_id,
                        kind=sub["type"],
                        time=datetime.fromtimestamp(when, UTC) if isinstance(when, int) else datetime.now(UTC),
                        message=sub.get("message") or event.get("message"),
                        snapshot=snapshot,
                        event_id=event.get("id"),
                    )
                    break

    async def _async_download(self, url: str | None) -> bytes | None:
        """Fetch the snapshot now: its signed URL expires within minutes."""
        if not url:
            return None
        try:
            async with async_get_clientsession(self._hass).get(url, timeout=10) as response:
                if response.status == 200:
                    return await response.read()
                _LOGGER.debug("Snapshot download answered %s", response.status)
        except Exception as err:
            _LOGGER.debug("Snapshot download failed: %s", err)
        return None
