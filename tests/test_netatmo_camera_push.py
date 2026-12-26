"""Netatmo Cameras (push): config flow, entities and detections."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pybticino.exceptions import AuthError

from custom_components.netatmo_camera_push.const import DOMAIN

from .conftest import CAMERA_ID, HOME_ID, INTERCOM_ID, make_account

SNAPSHOT = b"\xff\xd8jpeg"


def _push(kind: str = "human", *, home: str = HOME_ID, camera: str = CAMERA_ID, event: str = "ev-1") -> dict:
    return {
        "type": "Websocket",
        "push_type": f"NOC-{kind}",
        "alert": "Person seen by Outdoor camera",
        "extra_params": {
            "event_type": kind,
            "home_id": home,
            "camera_id": camera,
            "device_id": camera,
            "event_id": event,
            "subevent_id": f"sub-{event}",
            "timestamp": 1796739258,
            "snapshot_url": "https://example.test/snapshot",
        },
    }


def _entity(hass: HomeAssistant, domain: str, suffix: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(domain, DOMAIN, f"{CAMERA_ID}_{suffix}")
    assert entity_id
    return entity_id


async def test_flow_creates_the_home_with_cameras(hass: HomeAssistant, mocked_cloud) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"username": "user@example.com", "password": "secret"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["home_id"] == HOME_ID
    assert result["title"] == "Home"


async def test_flow_aborts_without_cameras(hass: HomeAssistant, mocked_cloud, account) -> None:
    account.homes[HOME_ID].modules = [account.homes[HOME_ID].modules[1]]  # the intercom only
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"username": "u", "password": "p"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_cameras"


async def test_flow_asks_the_home_when_several_have_cameras(hass: HomeAssistant, mocked_cloud, account) -> None:
    second = make_account().homes[HOME_ID]
    second.id = "home-2"
    second.name = "Holiday home"
    account.homes["home-2"] = second
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"username": "u", "password": "p"})
    assert result["step_id"] == "select_home"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"home_id": "home-2"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Holiday home"


async def test_flow_reports_wrong_credentials(hass: HomeAssistant) -> None:
    auth = MagicMock()
    auth.get_access_token = AsyncMock(side_effect=AuthError("bad"))
    with patch("custom_components.netatmo_camera_push.config_flow.AuthHandler", return_value=auth):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"username": "u", "password": "p"})
    assert result["errors"] == {"base": "invalid_auth"}


async def test_one_device_per_camera_with_commercial_name_and_code(hass: HomeAssistant, setup_entry) -> None:
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), setup_entry.entry_id)
    device = next(d for d in devices if (DOMAIN, CAMERA_ID) in d.identifiers)
    assert device.model == "Smart Outdoor Camera (Presence)"
    assert device.model_id == "NOC"
    assert [d for d in devices if (DOMAIN, INTERCOM_ID) in d.identifiers] == [], "the intercom is not a camera"
    assert _entity(hass, "event", "detection")
    assert _entity(hass, "image", "last_detection")


async def _deliver(hass: HomeAssistant, entry, message: dict) -> None:
    with patch("custom_components.netatmo_camera_push.hub.PushHub._async_download", AsyncMock(return_value=SNAPSHOT)):
        await entry.runtime_data.hub.async_handle_push(message)
    await hass.async_block_till_done()


async def test_a_detection_fires_the_event_and_updates_the_image(hass: HomeAssistant, setup_entry, hass_client) -> None:
    event_id = _entity(hass, "event", "detection")
    image_id = _entity(hass, "image", "last_detection")
    await _deliver(hass, setup_entry, _push("vehicle"))

    state = hass.states.get(event_id)
    assert state.attributes["event_type"] == "vehicle"
    assert state.attributes["message"] == "Person seen by Outdoor camera"
    image = hass.states.get(image_id)
    assert image.attributes["detection"] == "vehicle"
    client = await hass_client()
    response = await client.get(image.attributes["entity_picture"])
    assert await response.read() == SNAPSHOT


async def test_copies_other_homes_and_non_detections_are_ignored(hass: HomeAssistant, setup_entry) -> None:
    event_id = _entity(hass, "event", "detection")
    await _deliver(hass, setup_entry, _push("human"))
    first = hass.states.get(event_id).state

    await _deliver(hass, setup_entry, _push("human"))  # the same alert again
    await _deliver(hass, setup_entry, _push("human", home="other-home", event="ev-2"))
    await _deliver(hass, setup_entry, _push("end_recording", event="ev-3"))
    await _deliver(hass, setup_entry, _push("human", camera=INTERCOM_ID, event="ev-4"))
    assert hass.states.get(event_id).state == first


async def test_unload_stops_listening(hass: HomeAssistant, setup_entry, push_client) -> None:
    assert await hass.config_entries.async_unload(setup_entry.entry_id)
    push_client.disconnect.assert_awaited()


def _status_entity(hass: HomeAssistant, domain: str, key: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(domain, DOMAIN, f"{CAMERA_ID}_{key}")
    assert entity_id, key
    return entity_id


async def test_status_entities_show_the_cloud_values(hass: HomeAssistant, setup_entry) -> None:
    assert hass.states.get(_status_entity(hass, "switch", "monitoring")).state == "on"
    assert hass.states.get(_status_entity(hass, "select", "floodlight")).state == "auto"
    assert hass.states.get(_status_entity(hass, "binary_sensor", "online")).state == "on"
    assert hass.states.get(_status_entity(hass, "sensor", "sd_card")).state == "ready"
    assert hass.states.get(_status_entity(hass, "sensor", "power_supply")).state == "correct"
    wifi = hass.states.get(_status_entity(hass, "sensor", "wifi_strength"))
    assert wifi.state == "-51"
    assert wifi.attributes["wifi_state"] == "high"
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), setup_entry.entry_id)
    assert next(d for d in devices if (DOMAIN, CAMERA_ID) in d.identifiers).sw_version == "3.26.0"


async def test_controls_send_setstate(hass: HomeAssistant, setup_entry, account) -> None:
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": _status_entity(hass, "switch", "monitoring")}, blocking=True
    )
    account.async_set_module_state.assert_awaited_with(HOME_ID, CAMERA_ID, {"monitoring": "off"})
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": _status_entity(hass, "select", "floodlight"), "option": "on"},
        blocking=True,
    )
    account.async_set_module_state.assert_awaited_with(HOME_ID, CAMERA_ID, {"floodlight": "on"})


async def test_a_disconnection_push_marks_the_camera_offline(hass: HomeAssistant, setup_entry) -> None:
    online = _status_entity(hass, "binary_sensor", "online")
    await _deliver(hass, setup_entry, _push("disconnection", event="ev-9"))
    assert hass.states.get(online).state == "off"


async def test_the_image_starts_from_the_last_detection_kept_by_the_cloud(
    hass: HomeAssistant, mocked_cloud, hass_client
) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=HOME_ID, data={"username": "u", "password": "p", "home_id": HOME_ID}
    )
    entry.add_to_hass(hass)
    with patch(
        "custom_components.netatmo_camera_push.hub.PushHub._async_download", AsyncMock(return_value=b"old-jpeg")
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    image = hass.states.get(_entity(hass, "image", "last_detection"))
    assert image.state != "unavailable"
    assert image.attributes["detection"] == "human"
    client = await hass_client()
    assert await (await client.get(image.attributes["entity_picture"])).read() == b"old-jpeg"


async def test_without_any_picture_the_image_is_unavailable(hass: HomeAssistant, setup_entry) -> None:
    # setup_entry downloads nothing (no patch): no picture
    assert hass.states.get(_entity(hass, "image", "last_detection")).state == "unavailable"


async def test_tokens_are_reused_so_no_password_login_at_each_start(hass: HomeAssistant, mocked_cloud) -> None:
    """Netatmo emails the owner at each password login: a restart must reuse the stored tokens."""
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    tokens = {"access_token": "a", "refresh_token": "r", "expires_at": 1.0}
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=HOME_ID,
        data={"username": "u", "password": "p", "home_id": HOME_ID, "initial_tokens": tokens},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    mocked_cloud.auth.set_tokens.assert_called_once_with(access_token="a", refresh_token="r", expires_at=1.0)
    assert "initial_tokens" not in entry.data, "moved to storage"

    # tokens that change are saved for the next start
    callback = mocked_cloud.auth_cls.call_args.kwargs["token_callback"]
    await callback({"access_token": "a2", "refresh_token": "r2", "expires_at": 2.0})
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    mocked_cloud.auth.set_tokens.assert_called_with(access_token="a2", refresh_token="r2", expires_at=2.0)


async def test_the_flow_hands_its_tokens_to_the_setup(hass: HomeAssistant, mocked_cloud) -> None:
    import custom_components.netatmo_camera_push.config_flow as flow_module

    captured = {}

    def make_auth(**kwargs):
        captured.update(kwargs)
        return mocked_cloud.auth

    async def login() -> str:
        await captured["token_callback"]({"access_token": "a", "refresh_token": "r", "expires_at": 1.0})
        return "a"

    mocked_cloud.auth.get_access_token = AsyncMock(side_effect=login)
    with patch.object(flow_module, "AuthHandler", side_effect=make_auth):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"username": "u", "password": "p"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    # the setup consumed the flow's tokens: no second password login
    mocked_cloud.auth.set_tokens.assert_called_with(access_token="a", refresh_token="r", expires_at=1.0)
    assert "initial_tokens" not in entry.data


async def test_live_stream_prefers_the_local_address(hass: HomeAssistant, aioclient_mock, setup_entry) -> None:
    from homeassistant.components.camera import async_get_stream_source

    aioclient_mock.get("https://vpn.example.test/abc/command/ping", json={"local_url": "http://192.0.2.10/key"})
    aioclient_mock.get("http://192.0.2.10/key/command/ping", json={"local_url": "http://192.0.2.10/key"})
    camera = _status_entity(hass, "camera", "live")
    assert await async_get_stream_source(hass, camera) == "http://192.0.2.10/key/live/files/high/index.m3u8"


async def test_live_stream_falls_back_to_netatmo(hass: HomeAssistant, aioclient_mock, setup_entry) -> None:
    from homeassistant.components.camera import async_get_stream_source

    aioclient_mock.get("https://vpn.example.test/abc/command/ping", json={"local_url": "http://192.0.2.10/key"})
    aioclient_mock.get("http://192.0.2.10/key/command/ping", exc=TimeoutError())
    camera = _status_entity(hass, "camera", "live")
    assert await async_get_stream_source(hass, camera) == "https://vpn.example.test/abc/live/files/high/index.m3u8"


async def test_live_snapshot(hass: HomeAssistant, aioclient_mock, setup_entry) -> None:
    from homeassistant.components.camera import async_get_image

    aioclient_mock.get("https://vpn.example.test/abc/command/ping", json={"local_url": "http://192.0.2.10/key"})
    aioclient_mock.get("http://192.0.2.10/key/command/ping", json={})
    aioclient_mock.get("http://192.0.2.10/key/live/snapshot_720.jpg", content=b"live-jpeg")
    image = await async_get_image(hass, _status_entity(hass, "camera", "live"))
    assert image.content == b"live-jpeg"


async def test_the_end_of_a_recording_fires_the_recording_event(hass: HomeAssistant, setup_entry) -> None:
    recording = _entity(hass, "event", "recording")
    await _deliver(hass, setup_entry, _push("end_recording", event="ev-rec"))
    assert hass.states.get(recording).attributes["event_type"] == "recording_ended"


async def test_each_kind_shows_the_app_choice(hass: HomeAssistant, setup_entry) -> None:
    people = hass.states.get(_status_entity(hass, "select", "action_humans"))
    assert people.state == "record_and_notify"
    assert people.attributes["options"] == ["ignore", "record", "record_and_notify"]
    assert hass.states.get(_status_entity(hass, "select", "action_animals")).state == "record"
    assert hass.states.get(_status_entity(hass, "select", "action_movements")).state == "ignore"
    assert hass.states.get(_status_entity(hass, "switch", "notifications_all_day")).state == "on"


async def _change_rule(hass, account, applied: bool = True):
    """sethomedata answers ok; the next topology read shows the section if applied."""
    calls = []

    async def post(endpoint, json_data=None, **kwargs):
        calls.append((endpoint, json_data))
        if applied:
            account.homes[HOME_ID].raw_data["NOC"] = json_data["home"]["NOC"]
        return {"status": "ok"}

    account._async_post_api_request = AsyncMock(side_effect=post)
    return calls


async def test_a_rule_change_is_sent_like_the_app_does(hass: HomeAssistant, setup_entry, account) -> None:
    calls = await _change_rule(hass, account)
    movements = _status_entity(hass, "select", "action_movements")
    await hass.services.async_call(
        "select", "select_option", {"entity_id": movements, "option": "record"}, blocking=True
    )
    assert len(calls) == 1
    endpoint, payload = calls[0]
    assert endpoint == "/api/sethomedata"
    assert payload["home"]["id"] == HOME_ID
    section = payload["home"]["NOC"]
    assert section["record_movements"] == "always" and section["notify_movements"] == "never"
    assert section["notify_humans"] == "always", "the other values are sent unchanged"
    assert hass.states.get(movements).state == "record"


async def test_a_change_the_cloud_does_not_keep_is_an_error(hass: HomeAssistant, setup_entry, account) -> None:
    from homeassistant.exceptions import HomeAssistantError

    await _change_rule(hass, account, applied=False)
    movements = _status_entity(hass, "select", "action_movements")
    with pytest.raises(HomeAssistantError, match="did not confirm"):
        await hass.services.async_call(
            "select", "select_option", {"entity_id": movements, "option": "record"}, blocking=True
        )
    assert hass.states.get(movements).state == "ignore"


async def test_a_notification_time_range_shows_its_times(hass: HomeAssistant, account, mocked_cloud) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    account.homes[HOME_ID].raw_data["NOC"].update(
        {"notification_begin": 8 * 3600, "notification_end": 22 * 3600 + 1800}
    )
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=HOME_ID, data={"username": "u", "password": "p", "home_id": HOME_ID}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(_status_entity(hass, "switch", "notifications_all_day")).state == "off"
    assert hass.states.get(_status_entity(hass, "time", "notifications_from")).state == "08:00:00"
    assert hass.states.get(_status_entity(hass, "time", "notifications_to")).state == "22:30:00"


async def test_all_day_notifications_switch_sets_the_range(hass: HomeAssistant, setup_entry, account) -> None:
    calls = await _change_rule(hass, account)
    all_day = _status_entity(hass, "switch", "notifications_all_day")
    assert hass.states.get(all_day).state == "on"
    await hass.services.async_call("switch", "turn_off", {"entity_id": all_day}, blocking=True)
    section = calls[-1][1]["home"]["NOC"]
    assert (section["notification_begin"], section["notification_end"]) == (8 * 3600, 22 * 3600)
    assert hass.states.get(all_day).state == "off"
    assert hass.states.get(_status_entity(hass, "time", "notifications_to")).state == "22:00:00"
    await hass.services.async_call("switch", "turn_on", {"entity_id": all_day}, blocking=True)
    assert hass.states.get(all_day).state == "on"


async def test_notification_times_are_seconds_from_midnight(hass: HomeAssistant, setup_entry, account) -> None:
    calls = await _change_rule(hass, account)
    start = _status_entity(hass, "time", "notifications_from")
    assert hass.states.get(start).state == "00:00:00"
    await hass.services.async_call("time", "set_value", {"entity_id": start, "time": "07:30"}, blocking=True)
    assert calls[-1][1]["home"]["NOC"]["notification_begin"] == 7 * 3600 + 30 * 60
    assert hass.states.get(start).state == "07:30:00"


async def test_only_when_nobody_home_is_shown(hass: HomeAssistant, setup_entry) -> None:
    attrs = hass.states.get(_status_entity(hass, "switch", "notifications_all_day")).attributes
    assert attrs["only_when_nobody_home"] is True


async def test_recordings_are_listed_and_played_from_the_camera(hass: HomeAssistant, setup_entry, account) -> None:
    from homeassistant.components import media_source
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "media_source", {})
    account.async_get_events.return_value = {
        "body": {
            "home": {
                "events": [
                    {
                        "id": "e1",
                        "type": "outdoor",
                        "time": 1796771578,
                        "module_id": CAMERA_ID,
                        "video_id": "vid-1",
                        "video_status": "available",
                        "message": "Persona",
                        "subevents": [{"type": "human", "vignette": {"url": "https://example.test/v.jpg"}}],
                    },
                    {"id": "e2", "module_id": CAMERA_ID, "video_id": "vid-2", "video_status": "deleted"},
                    {"id": "e3", "module_id": INTERCOM_ID, "video_id": "vid-3", "video_status": "available"},
                ]
            }
        }
    }
    root = await media_source.async_browse_media(hass, f"media-source://{DOMAIN}")
    assert [c.title for c in root.children] == ["Outdoor camera"]
    camera = await media_source.async_browse_media(hass, root.children[0].media_content_id)
    assert len(camera.children) == 1
    recording = camera.children[0]
    assert recording.title.startswith("Persona · ")
    assert recording.thumbnail == "https://example.test/v.jpg"
    played = await media_source.async_resolve_media(hass, recording.media_content_id, None)
    assert played.url == "https://vpn.example.test/abc/vod/vid-1/index.m3u8"
    assert played.mime_type == "application/x-mpegURL"


async def test_the_refresh_button_reads_a_change_made_in_the_app(hass: HomeAssistant, setup_entry, account) -> None:
    movements = _status_entity(hass, "select", "action_movements")
    account.homes[HOME_ID].raw_data["NOC"]["record_movements"] = "always"  # changed in the app
    await hass.services.async_call(
        "button", "press", {"entity_id": _status_entity(hass, "button", "refresh")}, blocking=True
    )
    assert hass.states.get(movements).state == "record"


async def test_entities_of_earlier_versions_are_removed(hass: HomeAssistant, mocked_cloud) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=HOME_ID, data={"username": "u", "password": "p", "home_id": HOME_ID}
    )
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    old = [
        registry.async_get_or_create("select", DOMAIN, f"{CAMERA_ID}_record_humans", config_entry=entry).entity_id,
        registry.async_get_or_create("sensor", DOMAIN, f"{CAMERA_ID}_notify_animals", config_entry=entry).entity_id,
        registry.async_get_or_create("sensor", DOMAIN, f"{CAMERA_ID}_action_movements", config_entry=entry).entity_id,
        registry.async_get_or_create("sensor", DOMAIN, f"{CAMERA_ID}_notification_range", config_entry=entry).entity_id,
    ]
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert [e for e in old if registry.async_get(e)] == []
    assert _status_entity(hass, "select", "action_movements"), "the current entity with the same suffix stays"


async def test_the_entities_are_grouped_by_section(hass: HomeAssistant, setup_entry) -> None:
    registry = er.async_get(hass)
    category = lambda domain, key: registry.async_get(_status_entity(hass, domain, key)).entity_category  # noqa: E731
    assert category("switch", "monitoring") is None
    assert category("select", "floodlight") is None
    assert category("select", "action_humans") == "config"
    assert category("switch", "notifications_all_day") == "config"
    assert category("time", "notifications_from") == "config"
    assert category("button", "refresh") == "config"
    assert category("sensor", "sd_card") == "diagnostic"


async def test_the_detection_rules_are_on_the_camera_and_the_old_sub_device_goes(
    hass: HomeAssistant, mocked_cloud
) -> None:
    from homeassistant.helpers import device_registry as dr
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=HOME_ID, data={"username": "u", "password": "p", "home_id": HOME_ID}
    )
    entry.add_to_hass(hass)
    devices = dr.async_get(hass)
    devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={(DOMAIN, CAMERA_ID)})
    old = devices.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, f"{CAMERA_ID}_detection_rules")}
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert devices.async_get(old.id) is None
    camera = devices.async_get_device_by_identifier((DOMAIN, CAMERA_ID), entry.entry_id)
    entities = er.async_get(hass)
    for kind in ("humans", "vehicles", "animals", "movements"):
        assert entities.async_get(_status_entity(hass, "select", f"action_{kind}")).device_id == camera.id
    assert hass.states.get(_status_entity(hass, "select", "action_humans")).name.endswith("People detection")


async def _press_restart(hass: HomeAssistant) -> None:
    await hass.services.async_call(
        "button", "press", {"entity_id": _status_entity(hass, "button", "restart")}, blocking=True
    )


async def test_restart_sends_the_app_command_through_netatmo(hass: HomeAssistant, aioclient_mock, setup_entry) -> None:
    aioclient_mock.get("https://vpn.example.test/abc/command/remote_reboot", json={"status": "ok"})

    await _press_restart(hass)

    _method, url, _data, _headers = aioclient_mock.mock_calls[-1]
    assert url.path == "/abc/command/remote_reboot"
    assert url.query["mac"] == CAMERA_ID


@pytest.mark.parametrize("failure", [{"status": 403}, {"exc": TimeoutError()}])
async def test_a_refused_restart_is_an_error_without_the_address(
    hass: HomeAssistant, aioclient_mock, setup_entry, failure
) -> None:
    aioclient_mock.get("https://vpn.example.test/abc/command/remote_reboot", **failure)

    with pytest.raises(HomeAssistantError) as error:
        await _press_restart(hass)

    assert "vpn.example.test" not in str(error.value)


async def _press_timelapse(hass: HomeAssistant, tmp_path) -> str:
    hass.config.media_dirs = {"local": str(tmp_path)}
    await hass.services.async_call(
        "button", "press", {"entity_id": _status_entity(hass, "button", "timelapse")}, blocking=True
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    return _status_entity(hass, "event", "recording")


async def test_the_timelapse_is_saved_in_the_media_folder(
    hass: HomeAssistant, aioclient_mock, setup_entry, tmp_path
) -> None:
    aioclient_mock.get("https://vpn.example.test/abc/command/ping", json={"local_url": "http://192.0.2.10/key"})
    aioclient_mock.get("http://192.0.2.10/key/command/ping", json={})
    aioclient_mock.get(
        "http://192.0.2.10/key/command/dl/timelapse", content=b"mp4-video", headers={"Content-Type": "video/mp4"}
    )

    event = hass.states.get(await _press_timelapse(hass, tmp_path))

    assert event.attributes["event_type"] == "timelapse_ready"
    saved = list((tmp_path / "Netatmo").glob("*/timelapse_*.mp4"))
    assert [p.read_bytes() for p in saved] == [b"mp4-video"]
    assert event.attributes["file"] == str(saved[0])
    assert event.attributes["media_content_id"].startswith("media-source://media_source/local/Netatmo/")
    assert hass.states.get(_status_entity(hass, "button", "timelapse")).attributes["in_progress"] is False
    from homeassistant.components import persistent_notification

    notes = persistent_notification._async_get_or_create_notifications(hass)
    assert any(n["title"] == "Timelapse ready" and "Outdoor camera" in n["message"] for n in notes.values())


async def test_a_timelapse_the_camera_does_not_give_is_reported(
    hass: HomeAssistant, aioclient_mock, setup_entry, tmp_path
) -> None:
    aioclient_mock.get("https://vpn.example.test/abc/command/ping", json={})
    aioclient_mock.get("https://vpn.example.test/abc/command/dl/timelapse", status=404)

    event = hass.states.get(await _press_timelapse(hass, tmp_path))

    assert event.attributes["event_type"] == "timelapse_failed"
    assert "404" in event.attributes["error"]
    from homeassistant.components import persistent_notification

    notes = persistent_notification._async_get_or_create_notifications(hass)
    assert any(n["title"] == "Timelapse failed" and "404" in n["message"] for n in notes.values())
    assert not list(tmp_path.rglob("*.mp4"))


async def test_only_the_last_timelapses_are_kept(tmp_path) -> None:
    from custom_components.netatmo_camera_push.timelapse import KEPT, _save

    for day in range(1, KEPT + 3):
        _save(tmp_path, f"timelapse_2026-12-{day:02d}_10-00.mp4", b"v")
    kept = sorted(p.name for p in tmp_path.glob("*.mp4"))
    assert len(kept) == KEPT and kept[0] == "timelapse_2026-12-03_10-00.mp4"


async def test_the_timelapses_are_in_the_camera_media_folder(hass: HomeAssistant, setup_entry, tmp_path) -> None:
    from homeassistant.components import media_source
    from homeassistant.setup import async_setup_component

    hass.config.media_dirs = {"local": str(tmp_path)}
    assert await async_setup_component(hass, "media_source", {})
    folder = tmp_path / "Netatmo" / "outdoor_camera"
    folder.mkdir(parents=True)
    (folder / "timelapse_2026-12-09_21-09.mp4").write_bytes(b"v")
    setup_entry.runtime_data.status.account.async_get_events = AsyncMock(
        return_value={"body": {"home": {"events": []}}}
    )

    root = await media_source.async_browse_media(hass, f"media-source://{DOMAIN}")
    camera = await media_source.async_browse_media(hass, root.children[0].media_content_id)
    assert camera.children[0].title == "Timelapse"
    timelapses = await media_source.async_browse_media(hass, camera.children[0].media_content_id)
    assert [c.title for c in timelapses.children] == ["Timelapse 09/12 21:09"]
    played = await media_source.async_resolve_media(hass, timelapses.children[0].media_content_id, None)
    assert played.url.startswith("/media/local/Netatmo/outdoor_camera/timelapse_2026-12-09_21-09.mp4")


def test_the_camera_video_is_encoded_again_into_a_clean_mp4(tmp_path) -> None:
    import av

    from custom_components.netatmo_camera_push.timelapse import _save

    source = tmp_path / "camera.mp4"
    with av.open(str(source), "w") as out:
        stream = out.add_stream("libx264", rate=24)
        stream.width, stream.height, stream.pix_fmt = 64, 48, "yuv420p"
        for _ in range(48):
            for packet in stream.encode(av.VideoFrame(64, 48, "yuv420p")):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)

    path = _save(tmp_path / "saved", "timelapse_2026-12-09_21-09.mp4", source.read_bytes())

    with av.open(str(path)) as video:
        assert round(video.duration / 1_000_000) == 2
        assert video.streams.video[0].codec_context.name == "h264"
    head = path.read_bytes()[:4096]
    assert head.find(b"moov") != -1, "the index is at the start: it plays at once"
    assert not list((tmp_path / "saved").glob("*.part")) and not list((tmp_path / "saved").glob("*.clean"))


def test_every_language_has_every_text_with_the_same_placeholders() -> None:
    import json
    import re
    from pathlib import Path

    folder = Path(__file__).parent.parent / "custom_components" / "netatmo_camera_push" / "translations"

    def texts(data, prefix=""):
        for key, value in data.items():
            if isinstance(value, dict):
                yield from texts(value, f"{prefix}{key}.")
            else:
                yield f"{prefix}{key}", value

    english = dict(texts(json.loads((folder / "en.json").read_text())))
    languages = sorted(path.stem for path in folder.glob("*.json"))
    assert len(languages) == 15, languages
    for path in folder.glob("*.json"):
        other = dict(texts(json.loads(path.read_text())))
        assert other.keys() == english.keys(), path.name
        for key, text in english.items():
            assert set(re.findall(r"{\w+}", other[key])) == set(re.findall(r"{\w+}", text)), (path.name, key)
