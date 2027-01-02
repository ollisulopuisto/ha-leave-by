"""The Leave-by integration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

from .api import DigitransitClient
from .const import (
    ATTR_ADDRESS,
    ATTR_ARRIVAL,
    ATTR_CHANNEL,
    ATTR_DRY_RUN,
    ATTR_ENTRY_ID,
    ATTR_PREFER,
    ATTR_ROUTER,
    CONF_API_KEY,
    CONF_ROUTER,
    DEFAULT_ROUTER,
    DOMAIN,
    PREFER_OPTIONS,
    ROUTER_OPTIONS,
    SERVICE_CHECK_NOW,
    SERVICE_TEST_NOTIFICATION,
    SERVICE_TRAVEL_TIME,
    STORAGE_VERSION,
    TEST_CHANNEL_OPTIONS,
)
from .scheduler import LeaveByRunner, get_bike_factor, get_home_coordinates

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

TRAVEL_TIME_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ADDRESS): cv.string,
        vol.Required(ATTR_ARRIVAL): cv.string,
        vol.Optional(ATTR_PREFER, default="auto"): vol.In(PREFER_OPTIONS),
        vol.Optional(ATTR_ROUTER): vol.In(ROUTER_OPTIONS),
        vol.Optional(ATTR_ENTRY_ID): cv.string,
    }
)

TEST_NOTIFICATION_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CHANNEL, default="all"): vol.In(TEST_CHANNEL_OPTIONS),
        vol.Optional(ATTR_ENTRY_ID): cv.string,
    }
)

CHECK_NOW_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_DRY_RUN, default=True): cv.boolean,
        vol.Optional(ATTR_ENTRY_ID): cv.string,
    }
)


@dataclass
class LeaveByData:
    """Runtime objects stored per config entry."""

    client: DigitransitClient
    runner: LeaveByRunner


type LeaveByConfigEntry = ConfigEntry[LeaveByData]


def _pick_entry(hass: HomeAssistant, entry_id: str | None) -> LeaveByConfigEntry:
    entries: list[LeaveByConfigEntry] = hass.config_entries.async_loaded_entries(DOMAIN)
    if entry_id:
        for entry in entries:
            if entry.entry_id == entry_id:
                return entry
        raise HomeAssistantError(f"Leave-by entry '{entry_id}' is not loaded")
    if not entries:
        raise HomeAssistantError("No Leave-by integration entry is loaded")
    return entries[0]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register domain services."""

    async def _async_handle_travel_time(call: ServiceCall) -> ServiceResponse:
        entry = _pick_entry(hass, call.data.get(ATTR_ENTRY_ID))
        home_coords = get_home_coordinates(hass)
        if home_coords is None:
            raise HomeAssistantError("zone.home must have latitude and longitude configured")

        arrival_dt = dt_util.parse_datetime(call.data[ATTR_ARRIVAL])
        if arrival_dt is None:
            raise HomeAssistantError(f"Invalid arrival datetime: {call.data[ATTR_ARRIVAL]}")
        local_tz = dt_util.get_default_time_zone()
        if arrival_dt.tzinfo is None:
            arrival_dt = arrival_dt.replace(tzinfo=local_tz)
        arrival_local = arrival_dt.astimezone(local_tz)

        cfg = {**entry.data, **entry.options}
        router = call.data.get(ATTR_ROUTER) or str(cfg.get(CONF_ROUTER, DEFAULT_ROUTER))

        result: dict[str, Any] = await entry.runtime_data.client.async_travel_time(
            address=call.data[ATTR_ADDRESS],
            arrival_local=arrival_local,
            home_lat=home_coords[0],
            home_lon=home_coords[1],
            prefer=call.data[ATTR_PREFER],
            router=router,
            bike_factor=get_bike_factor(hass, cfg),
        )
        return result

    async def _async_handle_test_notification(call: ServiceCall) -> ServiceResponse:
        entry = _pick_entry(hass, call.data.get(ATTR_ENTRY_ID))
        return await entry.runtime_data.runner.async_test_notification(
            channel=call.data[ATTR_CHANNEL]
        )

    async def _async_handle_check_now(call: ServiceCall) -> ServiceResponse:
        entry = _pick_entry(hass, call.data.get(ATTR_ENTRY_ID))
        return await entry.runtime_data.runner.async_check_now(dry_run=call.data[ATTR_DRY_RUN])

    hass.services.async_register(
        DOMAIN,
        SERVICE_TRAVEL_TIME,
        _async_handle_travel_time,
        schema=TRAVEL_TIME_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_TEST_NOTIFICATION,
        _async_handle_test_notification,
        schema=TEST_NOTIFICATION_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_CHECK_NOW,
        _async_handle_check_now,
        schema=CHECK_NOW_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: LeaveByConfigEntry) -> bool:
    """Set up Leave-by from a config entry."""
    cfg = {**entry.data, **entry.options}
    session = async_get_clientsession(hass)
    client = DigitransitClient(session=session, api_key=str(cfg[CONF_API_KEY]))
    runner = LeaveByRunner(hass=hass, entry=entry, client=client)
    await runner.async_load()

    entry.runtime_data = LeaveByData(client=client, runner=runner)

    unsub = async_track_time_change(hass, runner.async_run, minute="/5", second=0)
    entry.async_on_unload(unsub)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    hass.async_create_task(runner.async_run())
    return True


async def async_unload_entry(hass: HomeAssistant, entry: LeaveByConfigEntry) -> bool:
    """Unload a config entry."""
    return True


async def async_remove_entry(hass: HomeAssistant, entry: LeaveByConfigEntry) -> None:
    """Clean up persisted memory storage when removing an entry."""
    await Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}").async_remove()


async def _async_update_listener(hass: HomeAssistant, entry: LeaveByConfigEntry) -> None:
    """Reload the config entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)
