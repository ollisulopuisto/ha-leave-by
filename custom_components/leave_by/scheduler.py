"""Periodic calendar checker and notification dispatcher for Leave-by."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.script import Script, async_validate_actions_config
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .api import DigitransitClient
from .const import (
    CONF_ALWAYS_BIKE_ENTITY,
    CONF_ALWAYS_BIKE_KEYWORDS,
    CONF_BUFFER_ENTITY,
    CONF_BUFFER_MIN,
    CONF_CALENDARS,
    CONF_EXCLUDE_EXACT,
    CONF_EXCLUDE_KEYWORDS,
    CONF_HORIZON_ENTITY,
    CONF_HORIZON_MIN,
    CONF_IGNORE_ENTITY,
    CONF_IGNORE_LOCATIONS,
    CONF_LANGUAGE,
    CONF_NEVER_BIKE_ENTITY,
    CONF_NEVER_BIKE_KEYWORDS,
    CONF_NOTIFY_SERVICE,
    CONF_PERSON,
    CONF_PHONE_LEAD_ENTITY,
    CONF_PHONE_LEAD_MIN,
    CONF_REQUIRE_HOME,
    CONF_ROUTER,
    CONF_SPEECH_ACTION,
    CONF_SPEECH_LEAD_ENTITY,
    CONF_SPEECH_LEAD_MIN,
    CONF_TAG_BIKE,
    CONF_TAG_TRANSIT,
    DEFAULT_BUFFER_MIN,
    DEFAULT_HORIZON_MIN,
    DEFAULT_IGNORE_LOCATIONS,
    DEFAULT_LANGUAGE,
    DEFAULT_PHONE_LEAD_MIN,
    DEFAULT_REQUIRE_HOME,
    DEFAULT_ROUTER,
    DEFAULT_SPEECH_LEAD_MIN,
    DEFAULT_TAG_BIKE,
    DEFAULT_TAG_TRANSIT,
    DOMAIN,
    ERROR_ADDRESS_NOT_FOUND,
    ERROR_API_ERROR,
    ERROR_NO_ROUTE,
    MAX_SPEECH_ATTEMPTS,
    MEMORY_RETENTION_HOURS,
    STORAGE_VERSION,
)
from .logic import (
    build_failure_message,
    build_trip_messages,
    event_memory_key,
    filter_events,
    normalize_notify_service,
    parse_keywords,
    prune_memory,
    resolve_mode_preference,
    slugify_key,
)

_LOGGER = logging.getLogger(__name__)


def _merged_config(entry: ConfigEntry) -> dict[str, Any]:
    """Return config entry data overlaid with options."""
    return {**entry.data, **entry.options}


def _read_number_override(hass: HomeAssistant, entity_id: str | None, fallback: int) -> int:
    """Return integer state from an optional helper entity, or fallback."""
    if not entity_id:
        return fallback
    state = hass.states.get(entity_id)
    if state is None or state.state in ("unknown", "unavailable", ""):
        return fallback
    try:
        return int(float(state.state))
    except ValueError:
        return fallback


def _read_text_override(hass: HomeAssistant, entity_id: str | None, fallback: str) -> str:
    """Return text state from an optional helper entity, or fallback."""
    if not entity_id:
        return fallback
    state = hass.states.get(entity_id)
    if state is None or state.state in ("unknown", "unavailable"):
        return fallback
    return state.state


def get_home_coordinates(hass: HomeAssistant) -> tuple[float, float] | None:
    """Return (latitude, longitude) of zone.home if available."""
    zone = hass.states.get("zone.home")
    if zone is None:
        return None
    lat = zone.attributes.get("latitude")
    lon = zone.attributes.get("longitude")
    if lat is None or lon is None:
        return None
    return float(lat), float(lon)


class LeaveByRunner:
    """Coordinates periodic calendar checks, routing lookups, and notifications."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: DigitransitClient,
    ) -> None:
        self.hass = hass
        self.entry = entry
        self.client = client
        self._store: Store[dict[str, str]] = Store(
            hass,
            STORAGE_VERSION,
            f"{DOMAIN}.{entry.entry_id}",
        )
        self._memory: dict[str, str] | None = None
        self._speech_attempts: dict[str, int] = {}
        self._lock = asyncio.Lock()

    async def async_load(self) -> None:
        """Load persisted notification memory from disk."""
        data = await self._store.async_load()
        self._memory = data if isinstance(data, dict) else {}

    async def _async_save_memory(self) -> None:
        if self._memory is not None:
            await self._store.async_save(self._memory)

    async def async_run(self, _now: datetime | None = None) -> None:
        """Check upcoming calendar events and send due notifications."""
        async with self._lock:
            await self._async_run_locked()

    async def _async_run_locked(self) -> None:
        """Run one calendar check cycle while holding the runner lock."""
        if self._memory is None:
            await self.async_load()
        assert self._memory is not None

        now = dt_util.now()
        pruned = prune_memory(self._memory, now, max_age_hours=MEMORY_RETENTION_HOURS)
        memory_dirty = pruned != self._memory
        self._memory = pruned

        cfg = _merged_config(self.entry)
        calendars: list[str] = list(cfg.get(CONF_CALENDARS) or [])
        if not calendars:
            if memory_dirty:
                await self._async_save_memory()
            return

        person: str = str(cfg.get(CONF_PERSON) or "").strip()
        require_home: bool = bool(cfg.get(CONF_REQUIRE_HOME, DEFAULT_REQUIRE_HOME))
        is_person_home = not person or self.hass.states.is_state(person, "home")
        if require_home and not is_person_home:
            if memory_dirty:
                await self._async_save_memory()
            return

        home_coords = get_home_coordinates(self.hass)
        if home_coords is None:
            _LOGGER.warning("Leave-by skipped: zone.home has no latitude/longitude configured")
            if memory_dirty:
                await self._async_save_memory()
            return
        home_lat, home_lon = home_coords

        phone_lead = _read_number_override(
            self.hass,
            cfg.get(CONF_PHONE_LEAD_ENTITY),
            int(cfg.get(CONF_PHONE_LEAD_MIN, DEFAULT_PHONE_LEAD_MIN)),
        )
        speech_lead = _read_number_override(
            self.hass,
            cfg.get(CONF_SPEECH_LEAD_ENTITY),
            int(cfg.get(CONF_SPEECH_LEAD_MIN, DEFAULT_SPEECH_LEAD_MIN)),
        )
        buffer_min = _read_number_override(
            self.hass,
            cfg.get(CONF_BUFFER_ENTITY),
            int(cfg.get(CONF_BUFFER_MIN, DEFAULT_BUFFER_MIN)),
        )
        horizon_min = _read_number_override(
            self.hass,
            cfg.get(CONF_HORIZON_ENTITY),
            int(cfg.get(CONF_HORIZON_MIN, DEFAULT_HORIZON_MIN)),
        )

        ignore_list = parse_keywords(
            _read_text_override(
                self.hass,
                cfg.get(CONF_IGNORE_ENTITY),
                str(cfg.get(CONF_IGNORE_LOCATIONS, DEFAULT_IGNORE_LOCATIONS)),
            )
        )
        exclude_list = parse_keywords(cfg.get(CONF_EXCLUDE_KEYWORDS))
        exact_list = parse_keywords(cfg.get(CONF_EXCLUDE_EXACT))
        bike_list = parse_keywords(
            _read_text_override(
                self.hass,
                cfg.get(CONF_ALWAYS_BIKE_ENTITY),
                str(cfg.get(CONF_ALWAYS_BIKE_KEYWORDS) or ""),
            )
        )
        nobike_list = parse_keywords(
            _read_text_override(
                self.hass,
                cfg.get(CONF_NEVER_BIKE_ENTITY),
                str(cfg.get(CONF_NEVER_BIKE_KEYWORDS) or ""),
            )
        )

        router = str(cfg.get(CONF_ROUTER, DEFAULT_ROUTER))
        language = str(cfg.get(CONF_LANGUAGE, DEFAULT_LANGUAGE))
        notify_service = normalize_notify_service(cfg.get(CONF_NOTIFY_SERVICE))
        speech_action: list[dict[str, Any]] = list(cfg.get(CONF_SPEECH_ACTION) or [])
        if not notify_service and not speech_action:
            if memory_dirty:
                await self._async_save_memory()
            return
        tag_bike = str(cfg.get(CONF_TAG_BIKE, DEFAULT_TAG_BIKE))
        tag_transit = str(cfg.get(CONF_TAG_TRANSIT, DEFAULT_TAG_TRANSIT))

        try:
            agenda = await self.hass.services.async_call(
                "calendar",
                "get_events",
                {"duration": {"minutes": max(360, horizon_min)}},
                blocking=True,
                return_response=True,
                target={"entity_id": calendars},
            )
        except HomeAssistantError as err:
            _LOGGER.warning("Leave-by failed to read calendars: %s", err)
            if memory_dirty:
                await self._async_save_memory()
            return

        if not isinstance(agenda, dict):
            if memory_dirty:
                await self._async_save_memory()
            return

        events = filter_events(agenda, ignore_list, exclude_list, exact_list)
        local_tz = dt_util.get_default_time_zone()

        for event in events:
            start_dt = dt_util.parse_datetime(str(event.get("start") or ""))
            if start_dt is None:
                continue
            if start_dt.tzinfo is None:
                start_dt = start_dt.replace(tzinfo=local_tz)
            start_local = start_dt.astimezone(local_tz)

            until_start = round((start_local - now).total_seconds() / 60)
            key = event_memory_key(start_local, str(event.get("summary") or ""))

            if not (0 < until_start <= horizon_min):
                continue
            if f"FP|{key}" in self._memory:
                continue
            phone_sent = any(item.startswith(f"P|{key}|") for item in self._memory)
            if f"S|{key}" in self._memory and (phone_sent or not notify_service):
                continue

            prefer = resolve_mode_preference(event, bike_list, nobike_list, tag_bike, tag_transit)
            arrival_local = start_local - timedelta(minutes=buffer_min)
            trip = await self.client.async_travel_time(
                address=str(event.get("location") or ""),
                arrival_local=arrival_local,
                home_lat=home_lat,
                home_lon=home_lon,
                prefer=prefer,
                router=router,
            )

            error_code = trip.get("error")
            leave_at_iso = trip.get("leave_at_iso")
            if error_code or not leave_at_iso:
                fail_reason = str(error_code or ERROR_API_ERROR)
                _LOGGER.warning(
                    "Leave-by could not plan trip for '%s' (%s): %s",
                    event.get("summary"),
                    event.get("location"),
                    fail_reason,
                )
                fail_notify_key = f"F|{key}"
                if notify_service and fail_notify_key not in self._memory:
                    title, message = build_failure_message(
                        event, start_local, fail_reason, language
                    )
                    if await self._async_send_phone_notification(
                        notify_service, key, title, message
                    ):
                        self._memory[fail_notify_key] = now.isoformat()
                        memory_dirty = True
                notice_done = not notify_service or fail_notify_key in self._memory
                if notice_done and fail_reason in (ERROR_ADDRESS_NOT_FOUND, ERROR_NO_ROUTE):
                    self._memory[f"FP|{key}"] = now.isoformat()
                    memory_dirty = True
                continue

            leave_dt = dt_util.parse_datetime(leave_at_iso)
            if leave_dt is None:
                continue
            if leave_dt.tzinfo is None:
                leave_dt = leave_dt.replace(tzinfo=local_tz)
            until_leave = round((leave_dt - now).total_seconds() / 60)

            phone_key = f"P|{key}|{trip['leave_at']}"
            phone_due = (
                until_leave <= phone_lead and bool(notify_service) and phone_key not in self._memory
            )
            speech_due = (
                bool(speech_action)
                and until_leave <= speech_lead
                and f"S|{key}" not in self._memory
                and is_person_home
            )
            done_without_speech = (
                not speech_action
                and until_leave <= 0
                and (not notify_service or phone_due or phone_key in self._memory)
            )

            if not phone_due and not speech_due and not done_without_speech:
                continue

            title, message, speech = build_trip_messages(
                event, start_local, trip, until_leave, language
            )

            if phone_due and await self._async_send_phone_notification(
                notify_service, key, title, message
            ):
                self._memory[phone_key] = now.isoformat()
                memory_dirty = True

            if speech_due:
                attempts = self._speech_attempts.pop(key, 0) + 1
                spoken = await self._async_run_speech_action(speech_action, speech, title)
                if spoken or attempts >= MAX_SPEECH_ATTEMPTS:
                    self._memory[f"S|{key}"] = now.isoformat()
                    memory_dirty = True
                else:
                    self._speech_attempts[key] = attempts
            elif done_without_speech and (not notify_service or phone_key in self._memory):
                self._memory[f"S|{key}"] = now.isoformat()
                memory_dirty = True

        if memory_dirty:
            await self._async_save_memory()

    async def _async_send_phone_notification(
        self,
        notify_service: str,
        key: str,
        title: str,
        message: str,
    ) -> bool:
        """Send a silent phone notification with a replaceable tag; return True if it was sent."""
        try:
            await self.hass.services.async_call(
                "notify",
                notify_service,
                {
                    "title": title,
                    "message": message,
                    "data": {
                        "tag": f"leave-by-{slugify_key(key)}",
                        "push": {
                            "sound": "none",
                            "interruption-level": "passive",
                        },
                        "channel": "leave_by",
                        "importance": "low",
                    },
                },
                blocking=True,
            )
        except (HomeAssistantError, vol.Invalid) as err:
            _LOGGER.warning("Leave-by failed to send notify.%s: %s", notify_service, err)
            return False
        return True

    async def _async_run_speech_action(
        self,
        speech_action: list[dict[str, Any]],
        message: str,
        title: str,
    ) -> bool:
        """Run the user-configured announcement actions; return True if they succeeded."""
        try:
            # The stored actions are plain data. Validation turns their strings into templates.
            actions = await async_validate_actions_config(
                self.hass, cv.SCRIPT_SCHEMA(speech_action)
            )
            script = Script(self.hass, actions, f"{DOMAIN}_speech", DOMAIN)
            await script.async_run(
                run_variables={"message": message, "title": title},
                context=Context(),
            )
        except (HomeAssistantError, vol.Invalid) as err:
            _LOGGER.warning("Leave-by speech action failed: %s", err)
            return False
        return True
