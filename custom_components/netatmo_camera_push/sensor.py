"""Diagnostics of each camera: SD card, power supply, Wi-Fi."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import SIGNAL_STRENGTH_DECIBELS_MILLIWATT, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import NetatmoCameraPushEntry
from .entity import CameraStatusEntity

# Netatmo's codes (homestatus): sd_status and alim_status.
SD_STATUS = {1: "missing", 2: "inserted", 3: "formatted", 4: "ready", 5: "defective", 6: "incompatible", 7: "full"}
POWER_STATUS = {1: "insufficient", 2: "correct"}


async def async_setup_entry(
    hass: HomeAssistant, entry: NetatmoCameraPushEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Add the diagnostics the cameras report."""
    status = entry.runtime_data.status
    entities: list[SensorEntity] = []
    for camera_id in status.cameras:
        fields = (status.data or {}).get(camera_id, {})
        if "sd_status" in fields:
            entities.append(CodeSensor(status, camera_id, "sd_status", "sd_card", SD_STATUS))
        if "alim_status" in fields:
            entities.append(CodeSensor(status, camera_id, "alim_status", "power_supply", POWER_STATUS))
        if "wifi_strength" in fields:
            entities.append(WifiSensor(status, camera_id))
    async_add_entities(entities)


class CodeSensor(CameraStatusEntity, SensorEntity):
    """A status code shown as a word."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, camera_id: str, field: str, key: str, codes: dict[int, str]) -> None:
        """Initialize for one camera and one code."""
        super().__init__(coordinator, camera_id, key)
        self._field = field
        self._codes = codes
        self._attr_translation_key = key
        self._attr_options = [*codes.values(), "unknown_code"]

    @property
    def native_value(self) -> str | None:
        """The word of the code; a code Netatmo added later shows as unknown_code."""
        code = self.status.get(self._field)
        if code is None:
            return None
        return self._codes.get(code, "unknown_code")

    @property
    def extra_state_attributes(self) -> dict[str, int | None]:
        """The code as the cloud sends it."""
        return {"code": self.status.get(self._field)}


class WifiSensor(CameraStatusEntity, SensorEntity):
    """The Wi-Fi signal in dBm: Netatmo sends it without the minus sign (51 = -51 dBm, "high")."""

    _attr_translation_key = "wifi_strength"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_device_class = SensorDeviceClass.SIGNAL_STRENGTH
    _attr_native_unit_of_measurement = SIGNAL_STRENGTH_DECIBELS_MILLIWATT

    def __init__(self, coordinator, camera_id: str) -> None:
        """Initialize for one camera."""
        super().__init__(coordinator, camera_id, "wifi_strength")

    @property
    def native_value(self) -> int | None:
        """The signal in dBm."""
        value = self.status.get("wifi_strength")
        return -abs(value) if isinstance(value, int) else None

    @property
    def extra_state_attributes(self) -> dict[str, str | None]:
        """Netatmo's own judgement of the signal (low / medium / high)."""
        return {"wifi_state": self.status.get("wifi_state")}
