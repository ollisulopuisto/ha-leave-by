"""Periodic calendar checker and notification dispatcher for Leave-by."""

from __future__ import annotations

import asyncio
import logging
import math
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
    CONF_BIKE_FACTOR,
    CONF_BIKE_FACTOR_ENTITY,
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
    DEFAULT_BIKE_FACTOR,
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
    build_test_messages,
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


def get_bike_factor(hass: HomeAssistant, cfg: dict[str, Any]) -> float:
    """Return the bike time multiplier from the helper, the fixed setting, or 1.0."""
    state = hass.states.get(str(cfg.get(CONF_BIKE_FACTOR_ENTITY) or ""))
    for value in (state.state if state else None, cfg.get(CONF_BIKE_FACTOR)):
        try:
            factor = float(value or 0)
        except ValueError:
            continue
        if math.isfinite(factor) and factor > 0:
            return factor
    return DEFAULT_BIKE_FACTOR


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
            await self._async_run_locked(dry_run=False)

    async def async_check_now(self, dry_run: bool = True) -> dict[str, Any]:
        """Run a calendar check immediately and return a diagnostic report."""
        async with self._lock:
            return await self._async_run_locked(dry_run=dry_run)

    async def async_test_notification(self, channel: str = "all") -> dict[str, Any]:
        """Send a sample phone notification and/or announcement without touching memory."""
        cfg = _merged_config(self.entry)
        language = str(cfg.get(CONF_LANGUAGE, DEFAULT_LANGUAGE))
        notify_service = normalize_notify_service(cfg.get(CONF_NOTIFY_SERVICE))
        speech_action: list[dict[str, Any]] = list(cfg.get(CONF_SPEECH_ACTION) or [])

        title, message, speech = build_test_messages(dt_util.now(), language)

        phone_sent = False
        if channel not in ("all", "phone"):
            phone_status = "skipped"
        elif not notify_service:
            phone_status = "not_configured"
        elif await self._async_send_phone_notification(notify_service, "test", title, message):
            phone_sent = True
            phone_status = "sent"
        else:
            phone_status = "failed"

        speech_sent = False
        if channel not in ("all", "speech"):
            speech_status = "skipped"
        elif not speech_action:
            speech_status = "not_configured"
        elif await self._async_run_speech_action(speech_action, speech, title):
            speech_sent = True
            speech_status = "sent"
        else:
            speech_status = "failed"

        return {
            "channel": channel,
            "language": language,
            "notify_service": notify_service or None,
            "speech_configured": bool(speech_action),
            "phone_sent": phone_sent,
            "phone_status": phone_status,
            "speech_sent": speech_sent,
            "speech_status": speech_status,
            "title": title,
            "message": message,
            "speech": speech,
        }

    async def _async_run_locked(self, *, dry_run: bool = False) -> dict[str, Any]:
        """Run one calendar check cycle while holding the runner lock."""
        if self._memory is None:
            await self.async_load()
        assert self._memory is not None

        now = dt_util.now()
        pruned = prune_memory(self._memory, now, max_age_hours=MEMORY_RETENTION_HOURS)
        memory_dirty = False
        if not dry_run:
            memory_dirty = pruned != self._memory
            self._memory = pruned
        memory = pruned if dry_run else self._memory

        report: dict[str, Any] = {
            "dry_run": dry_run,
            "checked_at": now.isoformat(),
            "skipped_reason": None,
            "events_checked": 0,
            "events": [],
        }

        cfg = _merged_config(self.entry)
        calendars: list[str] = list(cfg.get(CONF_CALENDARS) or [])
        if not calendars:
            report["skipped_reason"] = "no_calendars"
            if memory_dirty:
                await self._async_save_memory()
            return report

        person: str = str(cfg.get(CONF_PERSON) or "").strip()
        require_home: bool = bool(cfg.get(CONF_REQUIRE_HOME, DEFAULT_REQUIRE_HOME))
        is_person_home = not person or self.hass.states.is_state(person, "home")
        if require_home and not is_person_home:
            report["skipped_reason"] = "person_not_home"
            if memory_dirty:
                await self._async_save_memory()
            return report

        home_coords = get_home_coordinates(self.hass)
        if home_coords is None:
            _LOGGER.warning("Leave-by skipped: zone.home has no latitude/longitude configured")
            report["skipped_reason"] = "no_home_zone"
            if memory_dirty:
                await self._async_save_memory()
            return report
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
            report["skipped_reason"] = "no_notifications_configured"
            if memory_dirty:
                await self._async_save_memory()
            return report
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
            report["skipped_reason"] = "calendar_error"
            if memory_dirty:
                await self._async_save_memory()
            return report

        if not isinstance(agenda, dict):
            report["skipped_reason"] = "invalid_calendar_response"
            if memory_dirty:
                await self._async_save_memory()
            return report

        events = filter_events(agenda, ignore_list, exclude_list, exact_list)
        local_tz = dt_util.get_default_time_zone()
        events_report: list[dict[str, Any]] = report["events"]

        # The trips are planned before any of them is acted on. Each one is a
        # round trip to Digitransit, so asking for them one after another made
        # a check with five events wait five times over; asking together makes
        # it wait once. What happens with a trip - the notifications, the
        # memory - still runs in event order, below.
        planned: list[dict[str, Any]] = []

        for event in events:
            start_dt = dt_util.parse_datetime(str(event.get("start") or ""))
            if start_dt is None:
                continue
            if start_dt.tzinfo is None:
                start_dt = start_dt.replace(tzinfo=local_tz)
            start_local = start_dt.astimezone(local_tz)

            until_start = round((start_local - now).total_seconds() / 60)
            key = event_memory_key(start_local, str(event.get("summary") or ""))
            event_info: dict[str, Any] = {
                "summary": str(event.get("summary") or ""),
                "start": start_local.isoformat(),
                "location": str(event.get("location") or ""),
                "until_start_min": until_start,
            }
            entry: dict[str, Any] = {
                "event": event,
                "start_local": start_local,
                "event_info": event_info,
                "key": key,
                "trip_args": None,
            }
            planned.append(entry)

            if not (0 < until_start <= horizon_min):
                event_info["status"] = "outside_horizon"
                continue
            if f"FP|{key}" in memory:
                event_info["status"] = "already_sent"
                continue
            phone_sent = any(item.startswith(f"P|{key}|") for item in memory)
            if f"S|{key}" in memory and (phone_sent or not notify_service):
                event_info["status"] = "already_sent"
                continue

            prefer = resolve_mode_preference(event, bike_list, nobike_list, tag_bike, tag_transit)
            event_info["prefer"] = prefer
            entry["trip_args"] = {
                "address": str(event.get("location") or ""),
                "arrival_local": start_local - timedelta(minutes=buffer_min),
                "prefer": prefer,
                "bike_factor": get_bike_factor(self.hass, cfg),
            }

        waiting_for_trip = [entry for entry in planned if entry["trip_args"] is not None]
        if waiting_for_trip:
            results = await asyncio.gather(
                *[
                    self.client.async_travel_time(
                        home_lat=home_lat, home_lon=home_lon, router=router, **entry["trip_args"]
                    )
                    for entry in waiting_for_trip
                ],
                return_exceptions=True,
            )
            for entry, result in zip(waiting_for_trip, results, strict=True):
                # A trip that blew up is the same failure it was when the call
                # was awaited in the loop: this event reports an API error and
                # the others are planned anyway.
                entry["trip"] = (
                    {"error": ERROR_API_ERROR} if isinstance(result, BaseException) else result
                )

        for entry in planned:
            event = entry["event"]
            start_local = entry["start_local"]
            event_info = entry["event_info"]
            key = entry["key"]

            if entry["trip_args"] is None:
                events_report.append(event_info)
                continue

            trip = entry["trip"]
            error_code = trip.get("error")
            leave_at_iso = trip.get("leave_at_iso")
            if error_code or not leave_at_iso:
                fail_reason = str(error_code or ERROR_API_ERROR)
                title, message = build_failure_message(event, start_local, fail_reason, language)
                event_info.update(
                    {
                        "status": "error",
                        "error": fail_reason,
                        "title": title,
                        "message": message,
                    }
                )
                events_report.append(event_info)
                if dry_run:
                    continue
                _LOGGER.warning(
                    "Leave-by could not plan trip for '%s' (%s): %s",
                    event.get("summary"),
                    event.get("location"),
                    fail_reason,
                )
                fail_notify_key = f"F|{key}"
                if (
                    notify_service
                    and fail_notify_key not in self._memory
                    and await self._async_send_phone_notification(
                        notify_service, key, title, message
                    )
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
                until_leave <= phone_lead and bool(notify_service) and phone_key not in memory
            )
            speech_due = (
                bool(speech_action)
                and until_leave <= speech_lead
                and f"S|{key}" not in memory
                and is_person_home
            )
            done_without_speech = (
                not speech_action
                and until_leave <= 0
                and (not notify_service or phone_due or phone_key in memory)
            )

            event_info.update(
                {
                    "best": trip.get("best"),
                    "travel_min": trip.get("travel_min"),
                    "leave_at": trip.get("leave_at"),
                    "until_leave_min": until_leave,
                    "phone_due": phone_due,
                    "speech_due": speech_due,
                }
            )

            if not phone_due and not speech_due and not done_without_speech:
                event_info["status"] = "waiting"
                if dry_run:
                    title, message, speech = build_trip_messages(
                        event, start_local, trip, until_leave, language
                    )
                    event_info.update({"title": title, "message": message, "speech": speech})
                events_report.append(event_info)
                continue

            title, message, speech = build_trip_messages(
                event, start_local, trip, until_leave, language
            )
            event_info.update({"title": title, "message": message, "speech": speech})

            if dry_run:
                event_info["status"] = "due" if (phone_due or speech_due) else "waiting"
                events_report.append(event_info)
                continue

            sent_phone = False
            if phone_due and await self._async_send_phone_notification(
                notify_service, key, title, message
            ):
                self._memory[phone_key] = now.isoformat()
                memory_dirty = True
                sent_phone = True

            spoken = False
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

            event_info.update(
                {
                    "status": "sent" if (sent_phone or spoken) else "waiting",
                    "phone_sent": sent_phone,
                    "speech_sent": spoken,
                }
            )
            events_report.append(event_info)

        report["events_checked"] = len(events_report)
        if memory_dirty:
            await self._async_save_memory()
        return report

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
