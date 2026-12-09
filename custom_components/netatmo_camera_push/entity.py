"""The device of a Netatmo camera, and the base of its status entities."""

from __future__ import annotations

from typing import Any

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import CameraStatusCoordinator

# Commercial names of the camera modules; the code stays as model_id.
CAMERA_MODELS = {
    "NOC": "Smart Outdoor Camera (Presence)",
    "NOC2": "Smart Outdoor Camera",
    "NACamera": "Smart Indoor Camera (Welcome)",
    "NPC": "Smart Indoor Camera",
}


def camera_device(camera_id: str, camera: dict[str, Any], status: dict[str, Any] | None = None) -> DeviceInfo:
    """Return the device of one camera."""
    module_type = str(camera.get("type", ""))
    firmware = (status or {}).get("firmware_name") or camera.get("firmware_name")
    fields: dict[str, Any] = {
        "identifiers": {(DOMAIN, camera_id)},
        "name": camera.get("name") or camera_id,
        "manufacturer": "Netatmo",
        "model": CAMERA_MODELS.get(module_type, module_type or None),
        "model_id": module_type or None,
    }
    if firmware:  # an unknown firmware must not erase the known one
        fields["sw_version"] = str(firmware)
    return DeviceInfo(**fields)


class CameraStatusEntity(CoordinatorEntity[CameraStatusCoordinator]):
    """An entity that shows a field of one camera's status."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: CameraStatusCoordinator, camera_id: str, key: str) -> None:
        """Initialize for one camera and one field."""
        super().__init__(coordinator)
        self._camera_id = camera_id
        self._attr_unique_id = f"{camera_id}_{key}"
        self._attr_device_info = camera_device(
            camera_id, coordinator.cameras[camera_id], (coordinator.data or {}).get(camera_id)
        )

    @property
    def status(self) -> dict[str, Any]:
        """The camera's last status."""
        return (self.coordinator.data or {}).get(self._camera_id, {})

    @property
    def available(self) -> bool:
        """Available while the camera's status is known."""
        return super().available and bool(self.status)
