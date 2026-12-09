"""The floodlight of the outdoor cameras: automatic, on or off."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import NetatmoCameraPushEntry
from .entity import CameraStatusEntity

FLOODLIGHT_MODES = ["auto", "on", "off"]

# What the cameras of a type do for each kind of detection: a setting of the HOME per camera type
# (homesdata, "NOC": record_humans + notify_humans...), the app's "Ignore / Record only / Record and notify".
DETECTION_KINDS = ("humans", "vehicles", "animals", "movements")
# The app's three choices. The cloud also knows "empty" (only when nobody is home) for record_* and
# notify_*; a combination the app does not offer shows as no option, with the values as attributes.
KIND_ACTIONS = {
    "ignore": {"record": "never", "notify": "never"},
    "record": {"record": "always", "notify": "never"},
    "record_and_notify": {"record": "always", "notify": "always"},
}


async def async_setup_entry(
    hass: HomeAssistant, entry: NetatmoCameraPushEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Add the floodlight select and the detection rules of each camera."""
    status = entry.runtime_data.status
    entities: list[SelectEntity] = [
        FloodlightSelect(status, camera_id)
        for camera_id in status.cameras
        if "floodlight" in (status.data or {}).get(camera_id, {})
    ]
    for camera_id, camera in status.cameras.items():
        settings = status.home_settings.get(str(camera.get("type")), {})
        entities.extend(
            KindActionSelect(status, camera_id, kind) for kind in DETECTION_KINDS if f"record_{kind}" in settings
        )
    async_add_entities(entities)


class FloodlightSelect(CameraStatusEntity, SelectEntity):
    """The floodlight mode."""

    _attr_translation_key = "floodlight"
    _attr_options = FLOODLIGHT_MODES

    def __init__(self, coordinator, camera_id: str) -> None:
        """Initialize for one camera."""
        super().__init__(coordinator, camera_id, "floodlight")

    @property
    def current_option(self) -> str | None:
        """The mode as the cloud reports it."""
        value = self.status.get("floodlight")
        return value if value in FLOODLIGHT_MODES else None

    async def async_select_option(self, option: str) -> None:
        """Set the floodlight mode."""
        await self.coordinator.async_set_state(self._camera_id, {"floodlight": option})


class KindActionSelect(CameraStatusEntity, SelectEntity):
    """What the cameras of this type do for one kind of detection, with the app's choices."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, camera_id: str, kind: str) -> None:
        """Initialize for one camera and one kind."""
        super().__init__(coordinator, camera_id, f"action_{kind}")
        self._kind = kind
        self._type = str(coordinator.cameras[camera_id].get("type"))
        self._attr_translation_key = f"action_{kind}"
        self._attr_options = list(KIND_ACTIONS)

    @property
    def _settings(self) -> dict:
        return self.coordinator.home_settings.get(self._type, {})

    @property
    def current_option(self) -> str | None:
        """Ignore, record only, or record and notify; None for a combination the app does not offer."""
        pair = {
            "record": self._settings.get(f"record_{self._kind}"),
            "notify": self._settings.get(f"notify_{self._kind}"),
        }
        return next((action for action, values in KIND_ACTIONS.items() if values == pair), None)

    @property
    def extra_state_attributes(self) -> dict:
        """The two values as the cloud sends them."""
        return {
            "record": self._settings.get(f"record_{self._kind}"),
            "notify": self._settings.get(f"notify_{self._kind}"),
        }

    async def async_select_option(self, option: str) -> None:
        """Set the rule for this kind (for all the cameras of this type, as in the app)."""
        values = KIND_ACTIONS[option]
        await self.coordinator.async_set_home_settings(
            self._type, {f"record_{self._kind}": values["record"], f"notify_{self._kind}": values["notify"]}
        )
