"""Config flow for Navien Water Heater integration."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.config_entries import SOURCE_RECONFIGURE
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import DOMAIN
from .navien_api import NavilinkConnect

_LOGGER = logging.getLogger(__name__)

DEFAULT_POLLING_INTERVAL = 15

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required("username"): str,
        vol.Required("password"): str,
    }
)


def _polling_schema(default: int) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required("polling_interval", default=default): vol.All(
                vol.Coerce(int), vol.Range(min=10, max=120)
            )
        }
    )


def _reconfigure_schema(username: str) -> vol.Schema:
    """Credentials form for reconfigure; a blank password keeps the stored one."""
    return vol.Schema(
        {
            vol.Required("username", default=username): str,
            vol.Optional("password"): TextSelector(
                TextSelectorConfig(type=TextSelectorType.PASSWORD)
            ),
        }
    )


def _entry_title(username: str, device: dict) -> str:
    mac = device.get("deviceInfo", {}).get("macAddress", "UNKNOWN")
    return f"navien_{username}_{mac}"


class NavienConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for NaviLink."""

    VERSION = 1

    def __init__(self):
        self.username = ""
        self.password = ""
        self.device_info = None
        self.device_index = 0
        self.polling_interval = DEFAULT_POLLING_INTERVAL

    async def _validate_login(self, username: str, password: str) -> str | None:
        """Log in and fetch the device list. Returns an error key or None."""
        try:
            navien = NavilinkConnect(username, password, polling_interval=0)
            device_info = await navien.login()
        except Exception:  # pylint: disable=broad-except
            _LOGGER.exception("NaviLink login failed")
            return "invalid_auth"
        if not device_info:
            return "no_devices"
        self.device_info = device_info
        self.username = username
        self.password = password
        return None

    # ------------------------------------------------------------------ user

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle user and password for NaviLink account."""
        errors = {}
        if user_input is not None:
            error = await self._validate_login(
                user_input["username"], user_input["password"]
            )
            if error is None:
                return await self.async_step_pick_gateway()
            errors["base"] = error

        return self.async_show_form(
            step_id="user", data_schema=STEP_USER_DATA_SCHEMA, errors=errors
        )

    # ----------------------------------------------------------- reconfigure

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Change credentials, gateway, or polling interval of an existing entry."""
        entry = self._get_reconfigure_entry()
        errors = {}

        if user_input is not None:
            username = user_input["username"].strip()
            password = user_input.get("password") or entry.data.get("password", "")
            error = await self._validate_login(username, password)
            if error is None:
                return await self.async_step_pick_gateway()
            errors["base"] = error

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_reconfigure_schema(entry.data.get("username", "")),
            errors=errors,
            description_placeholders={"title": entry.title},
        )

    # ---------------------------------------------------------- shared steps

    async def async_step_pick_gateway(self, user_input=None) -> FlowResult:
        """Handle choosing the gateway."""
        if user_input is not None:
            self.device_index = user_input["gatewayID"]
            return await self.async_step_set_polling_interval()

        default_index = 0
        if self.source == SOURCE_RECONFIGURE:
            current = self._get_reconfigure_entry().data.get("device_index", 0)
            if 0 <= current < len(self.device_info):
                default_index = current

        choices = {
            index: device.get("deviceInfo", {}).get("deviceName", "UNKNOWN")
            for index, device in enumerate(self.device_info)
        }
        return self.async_show_form(
            step_id="pick_gateway",
            data_schema=vol.Schema(
                {vol.Required("gatewayID", default=default_index): vol.In(choices)}
            ),
        )

    async def async_step_set_polling_interval(self, user_input=None) -> FlowResult:
        """Handle polling interval for this gateway."""
        reconfiguring = self.source == SOURCE_RECONFIGURE
        entry = self._get_reconfigure_entry() if reconfiguring else None

        if user_input is None:
            default = (
                entry.data.get("polling_interval", DEFAULT_POLLING_INTERVAL)
                if entry
                else DEFAULT_POLLING_INTERVAL
            )
            return self.async_show_form(
                step_id="set_polling_interval", data_schema=_polling_schema(default)
            )

        title = _entry_title(self.username, self.device_info[self.device_index])
        data = {
            "username": self.username,
            "password": self.password,
            "device_index": self.device_index,
            "polling_interval": user_input["polling_interval"],
        }

        if reconfiguring:
            # Don't let a reconfigure collide with a different existing entry.
            for other in self._async_current_entries(include_ignore=False):
                if other.entry_id != entry.entry_id and other.unique_id == title:
                    return self.async_abort(reason="already_configured")
            return self.async_update_reload_and_abort(
                entry, unique_id=title, title=title, data=data
            )

        existing_entry = await self.async_set_unique_id(title)
        if not existing_entry:
            return self.async_create_entry(title=title, data=data)
        self.hass.config_entries.async_update_entry(existing_entry, data=data)
        await self.hass.config_entries.async_reload(existing_entry.entry_id)
        return self.async_abort(reason="reauth_successful")
