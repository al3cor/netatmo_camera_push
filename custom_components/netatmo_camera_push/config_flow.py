"""Config flow of Netatmo Cameras (push): the Netatmo account, then the home with the cameras."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pybticino import AsyncAccount, AuthHandler
from pybticino.exceptions import AuthError, PyBticinoException

from .const import CAMERA_TYPES, CONF_HOME_ID, CONF_INITIAL_TOKENS, DOMAIN

_LOGGER = logging.getLogger(__name__)

USER_SCHEMA = vol.Schema({vol.Required(CONF_USERNAME): str, vol.Required(CONF_PASSWORD): str})


def homes_with_cameras(account: AsyncAccount) -> dict[str, str]:
    """Return {home_id: "name (n cameras)"} for the homes that have a Netatmo camera."""
    homes = {}
    for home_id, home in account.homes.items():
        cameras = [m for m in home.modules if str((m.raw_data or {}).get("type", "")) in CAMERA_TYPES]
        if cameras:
            homes[home_id] = f"{home.name} ({len(cameras)})"
    return homes


class NetatmoCameraPushConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Ask for the account, then for the home when more than one has cameras."""

    VERSION = 1

    def __init__(self) -> None:
        """Start a flow."""
        self._credentials: dict[str, Any] = {}
        self._homes: dict[str, str] = {}
        self._tokens: dict[str, Any] | None = None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Log in to the Netatmo account."""
        errors: dict[str, str] = {}
        if user_input is not None:

            async def _keep_tokens(tokens: dict) -> None:
                self._tokens = tokens

            auth = AuthHandler(
                username=user_input[CONF_USERNAME],
                password=user_input[CONF_PASSWORD],
                session=async_get_clientsession(self.hass),
                token_callback=_keep_tokens,
            )
            try:
                await auth.get_access_token()
                account = AsyncAccount(auth)
                await account.async_update_topology()
            except AuthError:
                errors["base"] = "invalid_auth"
            except PyBticinoException:
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected error logging in to Netatmo")
                errors["base"] = "unknown"
            else:
                self._credentials = user_input
                self._homes = homes_with_cameras(account)
                if not self._homes:
                    return self.async_abort(reason="no_cameras")
                if len(self._homes) == 1:
                    return await self._async_create(next(iter(self._homes)))
                return await self.async_step_select_home()
        return self.async_show_form(step_id="user", data_schema=USER_SCHEMA, errors=errors)

    async def async_step_select_home(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose among the homes that have cameras."""
        if user_input is not None:
            return await self._async_create(user_input[CONF_HOME_ID])
        return self.async_show_form(
            step_id="select_home",
            data_schema=vol.Schema({vol.Required(CONF_HOME_ID): vol.In(self._homes)}),
        )

    async def _async_create(self, home_id: str) -> ConfigFlowResult:
        await self.async_set_unique_id(home_id)
        self._abort_if_unique_id_configured()
        title = self._homes[home_id].rsplit(" (", 1)[0]
        data = {**self._credentials, CONF_HOME_ID: home_id}
        if self._tokens:
            # the setup starts from this login instead of logging in again
            data[CONF_INITIAL_TOKENS] = self._tokens
        return self.async_create_entry(title=title, data=data)
