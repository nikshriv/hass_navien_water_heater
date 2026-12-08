"""Diagnostics support for Navien NaviLink.

Exposes the raw (unconverted) channel info and status payloads so that users
of unit types the integration doesn't fully support yet can share them.
"""
from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN

TO_REDACT = {
    "username",
    "password",
    "macAddress",
    "clientID",
    "additionalValue",
    "homeSeq",
    "userSeq",
    "location",
    "address",
    "city",
    "state",
    "installerId",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    navilink = hass.data[DOMAIN][entry.entry_id]
    return async_redact_data(
        {
            "entry": dict(entry.data),
            "connected": navilink.connected,
            "device": navilink.device_info,
            "channels": {
                str(number): {
                    "channel_info": channel.raw_channel_info,
                    "channel_status": channel.raw_channel_status,
                }
                for number, channel in navilink.channels.items()
            },
        },
        TO_REDACT,
    )
