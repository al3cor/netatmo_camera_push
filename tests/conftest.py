"""Fixtures: a Netatmo account with one home, one outdoor camera and an intercom."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.netatmo_camera_push.const import DOMAIN

HOME_ID = "home-1"
CAMERA_ID = "70:ee:50:00:00:01"
INTERCOM_ID = "00:03:50:00:00:01"


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations: None) -> None:
    """Load the integration from custom_components."""


def make_account(homes: dict | None = None) -> MagicMock:
    account = MagicMock()
    if homes is None:
        homes = {
            HOME_ID: MagicMock(
                id=HOME_ID,
                modules=[
                    MagicMock(id=CAMERA_ID, raw_data={"type": "NOC", "firmware_revision": 3026000}),
                    MagicMock(id=INTERCOM_ID, raw_data={"type": "BNCX"}),
                ],
            )
        }
        homes[HOME_ID].name = "Home"
        homes[HOME_ID].raw_data = {
            "NOC": {
                "record_humans": "always",
                "record_vehicles": "always",
                "record_animals": "always",
                "record_movements": "never",
                "notify_humans": "always",
                "notify_vehicles": "always",
                "notify_animals": "never",
                "notify_movements": "never",
                "enable_notification_range": "empty",
                "notification_begin": 0,
                "notification_end": 0,
            }
        }
        homes[HOME_ID].modules[0].name = "Outdoor camera"
        homes[HOME_ID].modules[1].name = "Intercom"
    account.homes = homes
    account.async_update_topology = AsyncMock()
    account.async_get_home_status = AsyncMock(
        return_value={
            "body": {
                "home": {
                    "modules": [
                        {
                            "id": CAMERA_ID,
                            "type": "NOC",
                            "monitoring": "on",
                            "floodlight": "auto",
                            "sd_status": 4,
                            "alim_status": 2,
                            "wifi_strength": 51,
                            "wifi_state": "high",
                            "firmware_name": "3.26.0",
                            "vpn_url": "https://vpn.example.test/abc",
                            "is_local": True,
                        }
                    ]
                }
            }
        }
    )
    account.async_set_module_state = AsyncMock()
    account.async_get_module_configs = AsyncMock(
        return_value={
            "body": {
                "home": {
                    "modules": [
                        {
                            "id": CAMERA_ID,
                            "type": "NOC",
                            "record_humans": "always",
                            "record_vehicles": "always",
                            "record_animals": "never",
                            "record_movements": "always",
                        }
                    ]
                }
            }
        }
    )
    account.async_set_module_configs = AsyncMock()
    account.async_get_events = AsyncMock(
        return_value={
            "body": {
                "home": {
                    "events": [
                        {
                            "id": "call",
                            "type": "outdoor",
                            "module_id": INTERCOM_ID,
                            "subevents": [{"type": "missed_call"}],
                        },
                        {
                            "id": "old-1",
                            "type": "outdoor",
                            "time": 1796771578,
                            "module_id": CAMERA_ID,
                            "message": "Person",
                            "subevents": [
                                {"type": "human", "time": 1796771578, "snapshot": {"url": "https://example.test/old"}}
                            ],
                        },
                    ]
                }
            }
        }
    )
    return account


@pytest.fixture
def account() -> MagicMock:
    return make_account()


@pytest.fixture
def push_client() -> MagicMock:
    client = MagicMock()
    client.run_forever = AsyncMock()
    client.disconnect = AsyncMock()
    return client


@pytest.fixture
def mocked_cloud(account, push_client):
    auth = MagicMock()
    auth.get_access_token = AsyncMock(return_value="token")
    auth.set_tokens = MagicMock()
    with (
        patch("custom_components.netatmo_camera_push.AuthHandler", return_value=auth) as auth_cls,
        patch("custom_components.netatmo_camera_push.AsyncAccount", return_value=account),
        patch("custom_components.netatmo_camera_push.WebsocketClient", return_value=push_client) as ws,
        patch("custom_components.netatmo_camera_push.config_flow.AuthHandler", return_value=auth),
        patch("custom_components.netatmo_camera_push.config_flow.AsyncAccount", return_value=account),
    ):
        ws.auth = auth
        ws.auth_cls = auth_cls
        yield ws


@pytest.fixture
async def setup_entry(hass, mocked_cloud) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=HOME_ID,
        title="Home",
        data={"username": "user@example.com", "password": "secret", "home_id": HOME_ID},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
