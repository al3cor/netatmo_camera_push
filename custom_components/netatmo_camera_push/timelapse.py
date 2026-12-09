"""The timelapse of a camera's last 24 hours, saved in Home Assistant's media folder.

The camera makes it when asked: <camera address>/command/dl/timelapse answers an
MP4 of what it recorded in the last 24 hours, the file the Home + Security app
saves with "Download onto my smartphone" (its "Last 24h" timelapse). Nothing is
changed on the camera or in the cloud. Making it can take a while, so it runs in
the background; the camera's Recording event and a notification say when it is
ready, or that it failed.

The camera's MP4 has frames with damaged macroblocks: FFmpeg conceals them, but
browsers stop with a decode error after about 2 seconds. So the video is encoded
again (PyAV, which Home Assistant ships for its stream component: about 20 s for
the 60 s, 720p video), into a clean H.264 MP4 that starts playing at once
(faststart), about a quarter of the size. If that fails, the camera's file is
kept as it is.
"""

from __future__ import annotations

import logging
import time
from fractions import Fraction
from pathlib import Path

from aiohttp import ClientError, ClientTimeout
from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util import dt as dt_util
from homeassistant.util import slugify

from .const import DOMAIN, SIGNAL_TIMELAPSE
from .coordinator import CameraStatusCoordinator

_LOGGER = logging.getLogger(__name__)

TIMELAPSE_PATH = "/command/dl/timelapse"
# the camera makes the video before sending it
TIMELAPSE_TIMEOUT = ClientTimeout(total=900, sock_connect=15)
MEDIA_FOLDER = "Netatmo"
# timelapses kept for each camera, the oldest are deleted
KEPT = 10


class TimelapseError(Exception):
    """The camera did not give the timelapse."""


def media_folder(hass: HomeAssistant, camera_name: str) -> Path:
    """The camera's timelapse folder, inside the "local" media folder (My media)."""
    base = hass.config.media_dirs.get("local") or hass.config.path("media")
    return Path(base) / MEDIA_FOLDER / (slugify(camera_name) or "camera")


async def _async_notify(hass: HomeAssistant, camera_id: str, key: str, **placeholders: str) -> None:
    """A notification in the user's language (texts in the translations, "exceptions" section).

    One per camera: a new timelapse replaces the notification of the previous one.
    """
    texts = await async_get_translations(hass, hass.config.language, "exceptions", [DOMAIN])
    prefix = f"component.{DOMAIN}.exceptions"
    title = texts.get(f"{prefix}.{key}_title.message", "Timelapse")
    message = texts.get(f"{prefix}.{key}.message", key)
    for name, value in placeholders.items():
        message = message.replace(f"{{{name}}}", value)
    persistent_notification.async_create(hass, message, title, f"{DOMAIN}_timelapse_{slugify(camera_id)}")


def _reencode(source: Path, target: Path) -> None:
    """Decode the camera's video (concealing its damaged frames) and encode it again."""
    import av

    with (
        av.open(str(source)) as inp,
        av.open(str(target), "w", format="mp4", options={"movflags": "+faststart"}) as out,
    ):
        src = inp.streams.video[0]
        fps = round(float(src.average_rate or 24)) or 24
        stream = out.add_stream("libx264", rate=fps, options={"preset": "veryfast", "crf": "23"})
        stream.width, stream.height, stream.pix_fmt = src.codec_context.width, src.codec_context.height, "yuv420p"
        stream.time_base = Fraction(1, fps)
        for count, frame in enumerate(inp.decode(src)):
            frame.pts, frame.time_base = count, Fraction(1, fps)
            for packet in stream.encode(frame):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)


def _save(folder: Path, name: str, video: bytes) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    partial = path.with_suffix(".part")
    partial.write_bytes(video)
    clean = path.with_suffix(".clean")
    try:
        _reencode(partial, clean)
    except Exception as err:
        _LOGGER.warning("Could not encode the timelapse again, kept as the camera sent it: %s", err)
        clean.unlink(missing_ok=True)
        partial.replace(path)
    else:
        clean.replace(path)
        partial.unlink(missing_ok=True)
    for old in sorted(folder.glob("timelapse_*.mp4"))[:-KEPT]:
        old.unlink(missing_ok=True)
    return path


async def async_make_timelapse(
    hass: HomeAssistant, coordinator: CameraStatusCoordinator, entry_id: str, camera_id: str, camera_name: str
) -> None:
    """Download the camera's timelapse and save it; the Recording event says how it went."""
    signal = SIGNAL_TIMELAPSE.format(entry_id=entry_id, camera_id=camera_id)
    started = time.monotonic()
    try:
        base = await coordinator.async_base_url(camera_id)
        if not base:
            raise TimelapseError("the camera is not reachable")
        _LOGGER.debug("Timelapse of %s requested (%s address)", camera_id, "vpn" if "netatmo" in base else "local")
        async with async_get_clientsession(hass).get(f"{base}{TIMELAPSE_PATH}", timeout=TIMELAPSE_TIMEOUT) as response:
            if response.status != 200:
                raise TimelapseError(f"the camera answered HTTP {response.status}")
            content_type = response.headers.get("Content-Type", "")
            video = await response.read()
        _LOGGER.debug(
            "Timelapse of %s: %d bytes, %s, in %.0f s", camera_id, len(video), content_type, time.monotonic() - started
        )
        if not video or content_type.startswith(("text/", "application/json")):
            raise TimelapseError(f"the camera sent no video ({content_type or 'empty'})")
        name = f"timelapse_{dt_util.now().strftime('%Y-%m-%d_%H-%M')}.mp4"
        path = await hass.async_add_executor_job(_save, media_folder(hass, camera_name), name, video)
    except (TimelapseError, ClientError, TimeoutError, OSError) as err:
        _LOGGER.warning("Timelapse of %s failed: %s", camera_name, err)
        async_dispatcher_send(hass, signal, {"event_type": "timelapse_failed", "error": str(err)})
        await _async_notify(hass, camera_id, "timelapse_failed", camera=camera_name, error=str(err))
        return
    _LOGGER.info("Timelapse of %s saved in %s", camera_name, path)
    media_id = f"media-source://media_source/local/{MEDIA_FOLDER}/{path.parent.name}/{path.name}"
    async_dispatcher_send(
        hass, signal, {"event_type": "timelapse_ready", "file": str(path), "media_content_id": media_id}
    )
    await _async_notify(
        hass,
        camera_id,
        "timelapse_ready",
        camera=camera_name,
        folder=f"{MEDIA_FOLDER}/{path.parent.name}",
        file=path.name,
        size=f"{(await hass.async_add_executor_job(lambda: path.stat().st_size)) / 1_000_000:.0f}",
    )
