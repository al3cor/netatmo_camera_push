"""Recordings of the cameras in Home Assistant's media browser.

The cloud's events of a camera carry the id of the video on its SD card
(video_status "available"); the camera serves it as HLS at
<vpn_url>/vod/<video_id>/index.m3u8, the way the Home + Security app plays it.
The vpn_url answers with Access-Control-Allow-Origin: *, so the browser plays it
from anywhere, at home or away.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.media_player import MediaClass, MediaType
from homeassistant.components.media_source import (
    BrowseMediaSource,
    MediaSource,
    MediaSourceItem,
    PlayMedia,
    Unresolvable,
    async_resolve_media,
)
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .timelapse import MEDIA_FOLDER, media_folder

# the media browser plays HLS with its HLS player only for this type (dialog-media-player-browse)
HLS = "application/x-mpegURL"
RECORDINGS_LISTED = 50
TIMELAPSE = "timelapse"


async def async_get_media_source(hass: HomeAssistant) -> MediaSource:
    """Return the recordings source."""
    return CameraRecordings(hass)


class CameraRecordings(MediaSource):
    """Browse each camera's recordings and play them."""

    name = "Netatmo Cameras"

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the source."""
        super().__init__(DOMAIN)
        self.hass = hass

    def _entries(self) -> list[Any]:
        return [e for e in self.hass.config_entries.async_entries(DOMAIN) if getattr(e, "runtime_data", None)]

    def _camera(self, entry_id: str, camera_id: str):
        entry = self.hass.config_entries.async_get_entry(entry_id)
        if entry is None or not getattr(entry, "runtime_data", None) or camera_id not in entry.runtime_data.cameras:
            raise Unresolvable(f"Unknown camera {camera_id}")
        return entry.runtime_data

    async def async_resolve_media(self, item: MediaSourceItem) -> PlayMedia:
        """The HLS of one recording."""
        try:
            entry_id, camera_id, video_id = item.identifier.split("/", 2)
        except ValueError as err:
            raise Unresolvable(f"Not a recording: {item.identifier}") from err
        data = self._camera(entry_id, camera_id)
        if video_id.startswith(f"{TIMELAPSE}/"):
            folder = media_folder(self.hass, data.cameras[camera_id].get("name") or camera_id)
            name = video_id.partition("/")[2]
            if "/" in name or not name.endswith(".mp4"):
                raise Unresolvable(f"Not a timelapse: {name}")
            return await async_resolve_media(
                self.hass, f"media-source://media_source/local/{MEDIA_FOLDER}/{folder.name}/{name}", None
            )
        vpn_url = (data.status.data or {}).get(camera_id, {}).get("vpn_url")
        if not vpn_url:
            raise Unresolvable("The camera is not reachable")
        return PlayMedia(f"{vpn_url}/vod/{video_id}/index.m3u8", HLS)

    async def async_browse_media(self, item: MediaSourceItem) -> BrowseMediaSource:
        """The cameras, then the recordings of one camera."""
        if not item.identifier:
            children = [
                self._folder(f"{entry.entry_id}/{camera_id}", camera.get("name") or camera_id)
                for entry in self._entries()
                for camera_id, camera in entry.runtime_data.cameras.items()
            ]
            return self._folder("", self.name, children)
        entry_id, _, camera_id = item.identifier.partition("/")
        camera_id, _, sub = camera_id.partition("/")
        data = self._camera(entry_id, camera_id)
        camera = data.cameras[camera_id]
        timelapses = await self.hass.async_add_executor_job(
            _timelapse_files, media_folder(self.hass, camera.get("name") or camera_id)
        )
        if sub == TIMELAPSE:
            children = [self._video(f"{entry_id}/{camera_id}/{TIMELAPSE}/{name}", title) for name, title in timelapses]
            return self._folder(item.identifier, "Timelapse", children, MediaClass.VIDEO)
        response = await data.status.account.async_get_events(data.status.home_id, size=RECORDINGS_LISTED)
        events = (response or {}).get("body", {}).get("home", {}).get("events", [])
        children = [
            self._recording(f"{entry_id}/{camera_id}/{event['video_id']}", event)
            for event in events
            if event.get("module_id") == camera_id
            and event.get("video_id")
            and event.get("video_status") == "available"
        ]
        if timelapses:
            children.insert(0, self._folder(f"{entry_id}/{camera_id}/{TIMELAPSE}", "Timelapse"))
        return self._folder(item.identifier, camera.get("name") or camera_id, children)

    def _folder(
        self, identifier: str, title: str, children: list | None = None, children_class: str | None = None
    ) -> BrowseMediaSource:
        return BrowseMediaSource(
            domain=DOMAIN,
            identifier=identifier,
            media_class=MediaClass.DIRECTORY,
            media_content_type=MediaType.VIDEO,
            title=title,
            can_play=False,
            can_expand=True,
            children=children,
            children_media_class=children_class
            or (MediaClass.VIDEO if identifier.count("/") == 1 else MediaClass.DIRECTORY),
        )

    @staticmethod
    def _recording(identifier: str, event: dict[str, Any]) -> BrowseMediaSource:
        when = event.get("time")
        stamp = dt_util.as_local(datetime.fromtimestamp(when, dt_util.UTC)).strftime("%d/%m %H:%M") if when else ""
        sub = (event.get("subevents") or [{}])[0]
        title = " · ".join(x for x in (event.get("message") or sub.get("message") or "", stamp) if x)
        thumbnail = (sub.get("vignette") or {}).get("url") or (sub.get("snapshot") or {}).get("url")
        return BrowseMediaSource(
            domain=DOMAIN,
            identifier=identifier,
            media_class=MediaClass.VIDEO,
            media_content_type=MediaType.VIDEO,
            title=title,
            can_play=True,
            can_expand=False,
            thumbnail=thumbnail,
        )

    @staticmethod
    def _video(identifier: str, title: str) -> BrowseMediaSource:
        return BrowseMediaSource(
            domain=DOMAIN,
            identifier=identifier,
            media_class=MediaClass.VIDEO,
            media_content_type=MediaType.VIDEO,
            title=title,
            can_play=True,
            can_expand=False,
        )


def _timelapse_files(folder) -> list[tuple[str, str]]:
    """The saved timelapses, newest first: (file name, "Timelapse 09/12 21:09")."""
    files = sorted(folder.glob("timelapse_*.mp4"), reverse=True) if folder.is_dir() else []
    result = []
    for path in files:
        try:
            when = datetime.strptime(path.stem, "timelapse_%Y-%m-%d_%H-%M").strftime("%d/%m %H:%M")
        except ValueError:
            when = path.stem
        result.append((path.name, f"Timelapse {when}"))
    return result
