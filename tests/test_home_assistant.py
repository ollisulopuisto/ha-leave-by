"""Tests that run the integration inside a real Home Assistant instance."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Any

import pytest
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.leave_by.const import (
    DIGITRANSIT_DEVELOPER_URL,
    DIGITRANSIT_GEOCODE_URL,
    DIGITRANSIT_ROUTE_URL_TEMPLATE,
    DOMAIN,
)

ROUTE_URL = DIGITRANSIT_ROUTE_URL_TEMPLATE.format(router="hsl")
ANNOUNCE = [{"action": "tts.say", "data": {"message": "{{ title }}: {{ message }}"}}]
CONFIG = {
    "api_key": "k",
    "router": "hsl",
    "language": "en",
    "calendars": ["calendar.a"],
    "person": "",
    "require_home": True,
    "notify_service": "notify.phone",
    "phone_lead_min": 60,
    "speech_action": [],
    "speech_lead_min": 60,
    "buffer_min": 10,
    "horizon_min": 120,
}


@pytest.fixture(autouse=True)
def _environment(enable_custom_integrations: None, hass_storage: dict[str, Any]) -> None:
    """Allow custom integrations and keep storage in memory."""


@pytest.fixture
def start(hass: HomeAssistant, aioclient_mock: Any, freezer: Any) -> datetime:
    """Set up an event 50 min away; the bus trip means leaving in 20 min."""
    freezer.move_to("2026-12-30 10:00:00+00:00")
    start = dt_util.now() + timedelta(minutes=50)
    hass.states.async_set("zone.home", "0", {"latitude": 60.2, "longitude": 24.9})
    aioclient_mock.get(
        DIGITRANSIT_GEOCODE_URL,
        json={"features": [{"geometry": {"coordinates": [24.94, 60.17]}}]},
    )
    leg = {
        "mode": "BUS",
        "from": {"name": "Home stop"},
        "route": {"shortName": "55"},
        "start": {"scheduledTime": (start - timedelta(minutes=28)).isoformat()},
    }
    itinerary = {
        "duration": 1200,
        "start": (start - timedelta(minutes=30)).isoformat(),
        "end": (start - timedelta(minutes=10)).isoformat(),
        "legs": [leg],
    }
    aioclient_mock.post(ROUTE_URL, json={"data": {"plan": {"itineraries": [itinerary]}}})

    async def get_events(call: ServiceCall) -> dict[str, Any]:
        event = {
            "start": start.isoformat(),
            "summary": "Dentist",
            "description": "#transit",
            "location": "Mannerheimintie 1",
        }
        return {"calendar.a": {"events": [event]}}

    hass.services.async_register(
        "calendar", "get_events", get_events, supports_response=SupportsResponse.ONLY
    )
    return start


def _flaky_service(
    hass: HomeAssistant, domain: str, service: str, failures: int
) -> list[ServiceCall]:
    """Register a service that raises for the first `failures` calls."""
    calls: list[ServiceCall] = []

    async def handler(call: ServiceCall) -> None:
        calls.append(call)
        if len(calls) <= failures:
            raise HomeAssistantError("device offline")

    hass.services.async_register(domain, service, handler)
    return calls


async def _setup(hass: HomeAssistant, **overrides: Any) -> MockConfigEntry:
    """Set up an entry; this already performs the first check."""
    entry = MockConfigEntry(domain=DOMAIN, data={**CONFIG, **overrides}, title="Leave-by")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _check(entry: MockConfigEntry, times: int = 1) -> None:
    for _ in range(times):
        await entry.runtime_data.runner.async_run()


# --- Setup, action and removal


async def test_config_flow_creates_entry(hass: HomeAssistant, start: datetime) -> None:
    async_mock_service(hass, "notify", "phone")
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["description_placeholders"] == {"developer_url": DIGITRANSIT_DEVELOPER_URL}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            "name": "Me",
            "api_key": "k",
            "router": "hsl",
            "language": "en",
            "calendars": ["calendar.a"],
        },
    )
    assert result["step_id"] == "notifications"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"person": "person.x", "notify_service": "notify.phone"}
    )
    assert result["type"] == "create_entry"
    assert result["title"] == "Me"
    assert result["data"]["person"] == "person.x"
    assert result["data"]["notify_service"] == "notify.phone"
    await hass.async_block_till_done()


async def test_travel_time_action(hass: HomeAssistant, start: datetime) -> None:
    async_mock_service(hass, "notify", "phone")
    await _setup(hass)
    result = await hass.services.async_call(
        DOMAIN,
        "travel_time",
        {"address": "Mannerheimintie 1", "arrival": start.isoformat()},
        blocking=True,
        return_response=True,
    )
    assert "error" not in result
    assert result["travel_min"] == 20


async def test_remove_entry(hass: HomeAssistant, start: datetime) -> None:
    async_mock_service(hass, "notify", "phone")
    entry = await _setup(hass)
    assert await hass.config_entries.async_remove(entry.entry_id)


# --- Announcements


async def test_announcement_templates_are_rendered(hass: HomeAssistant, start: datetime) -> None:
    spoken = async_mock_service(hass, "tts", "say")
    entry = await _setup(hass, notify_service="", speech_action=ANNOUNCE)
    await _check(entry)
    assert len(spoken) == 1
    message = spoken[0].data["message"]
    assert message.startswith("Dentist at ")
    assert "Bus 55" in message
    assert "{{" not in message


async def test_failed_announcement_is_retried(hass: HomeAssistant, start: datetime) -> None:
    spoken = _flaky_service(hass, "tts", "say", failures=1)
    entry = await _setup(hass, notify_service="", speech_action=ANNOUNCE)
    await _check(entry, times=3)
    assert len(spoken) == 2


async def test_failing_announcement_gives_up(hass: HomeAssistant, start: datetime) -> None:
    """A sequence that fails halfway must not repeat its working part until the event."""
    spoken = _flaky_service(hass, "tts", "say", failures=99)
    entry = await _setup(hass, notify_service="", speech_action=ANNOUNCE)
    await _check(entry, times=6)
    assert len(spoken) == 3


async def test_invalid_announcement_does_not_block_phone(
    hass: HomeAssistant, start: datetime
) -> None:
    sent = async_mock_service(hass, "notify", "phone")
    entry = await _setup(hass, speech_action=[{"nonsense": True}])
    await _check(entry)
    assert len(sent) == 1


# --- Phone notifications


async def test_phone_notification_is_sent_once(hass: HomeAssistant, start: datetime) -> None:
    sent = async_mock_service(hass, "notify", "phone")
    entry = await _setup(hass)
    await _check(entry, times=2)
    assert len(sent) == 1


async def test_failed_phone_notification_is_retried(hass: HomeAssistant, start: datetime) -> None:
    sent = _flaky_service(hass, "notify", "phone", failures=1)
    entry = await _setup(hass)
    await _check(entry, times=3)
    assert len(sent) == 2


async def test_failed_phone_notification_is_retried_after_announcement(
    hass: HomeAssistant, start: datetime
) -> None:
    sent = _flaky_service(hass, "notify", "phone", failures=1)
    spoken = async_mock_service(hass, "tts", "say")
    entry = await _setup(hass, speech_action=ANNOUNCE)
    await _check(entry, times=3)
    assert len(sent) == 2
    assert len(spoken) == 1


async def test_failed_phone_notification_is_retried_after_leave_time(
    hass: HomeAssistant, start: datetime, freezer: Any
) -> None:
    sent = _flaky_service(hass, "notify", "phone", failures=2)
    entry = await _setup(hass)
    freezer.tick(timedelta(minutes=25))
    await _check(entry, times=3)
    assert len(sent) == 3


async def test_phone_notification_follows_an_earlier_announcement(
    hass: HomeAssistant, start: datetime, freezer: Any
) -> None:
    sent = async_mock_service(hass, "notify", "phone")
    spoken = async_mock_service(hass, "tts", "say")
    entry = await _setup(hass, speech_action=ANNOUNCE, speech_lead_min=60, phone_lead_min=15)
    assert (len(spoken), len(sent)) == (1, 0)
    freezer.tick(timedelta(minutes=10))
    await _check(entry, times=2)
    assert (len(spoken), len(sent)) == (1, 1)


async def test_failed_route_failure_notice_is_retried(
    hass: HomeAssistant, start: datetime, aioclient_mock: Any
) -> None:
    aioclient_mock.clear_requests()
    aioclient_mock.get(DIGITRANSIT_GEOCODE_URL, json={"features": []})
    sent = _flaky_service(hass, "notify", "phone", failures=1)
    entry = await _setup(hass)
    await _check(entry, times=3)
    assert len(sent) == 2
    assert "address not found" in sent[-1].data["message"]


# --- Clearing optional fields. The frontend omits an emptied optional field entirely.

GENERAL = {"router": "hsl", "language": "en", "calendars": ["calendar.a"]}
CLEARABLE = {
    "general": (GENERAL, {"person": "person.x"}),
    "notifications": ({}, {"notify_service": "notify.phone"}),
    "filters": (
        {},
        {
            "ignore_locations": "zoom",
            "exclude_keywords": "gym",
            "exclude_exact": "maths",
            "always_bike_keywords": "pool",
            "never_bike_keywords": "airport",
            "tag_bike": "#b",
            "tag_transit": "#t",
        },
    ),
    "helpers": (
        {},
        {
            "phone_lead_entity": "input_number.a",
            "speech_lead_entity": "input_number.b",
            "buffer_entity": "input_number.c",
            "horizon_entity": "input_number.d",
            "ignore_entity": "input_text.a",
            "always_bike_entity": "input_text.b",
            "never_bike_entity": "input_text.c",
        },
    ),
}


@pytest.mark.parametrize("step", CLEARABLE)
async def test_optional_fields_can_be_cleared(
    hass: HomeAssistant, start: datetime, step: str
) -> None:
    async_mock_service(hass, "notify", "phone")
    required, values = CLEARABLE[step]
    entry = await _setup(hass, **values)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": step}
    )
    shown = {
        str(marker): (marker.description or {}).get("suggested_value")
        for marker in form["data_schema"].schema
    }
    assert {key: shown[key] for key in values} == values

    await hass.config_entries.options.async_configure(form["flow_id"], required)
    await hass.async_block_till_done()
    assert {key: entry.options[key] for key in values} == dict.fromkeys(values, "")


# --- Testing actions


async def test_test_notification_sends_phone_and_speech(
    hass: HomeAssistant, start: datetime
) -> None:
    sent = async_mock_service(hass, "notify", "phone")
    spoken = async_mock_service(hass, "tts", "say")
    entry = await _setup(hass, speech_action=ANNOUNCE, phone_lead_min=0, speech_lead_min=0)
    memory_before = dict(entry.runtime_data.runner._memory or {})
    assert (len(sent), len(spoken)) == (0, 0)

    result = await hass.services.async_call(
        DOMAIN,
        "test_notification",
        {"entry_id": entry.entry_id},
        blocking=True,
        return_response=True,
    )
    assert result["phone_sent"] is True
    assert result["phone_status"] == "sent"
    assert result["speech_sent"] is True
    assert result["speech_status"] == "sent"
    assert result["title"].startswith("Leave-by test at ")
    assert "{{" not in spoken[0].data["message"]
    assert len(sent) == 1
    assert sent[0].data["data"]["tag"] == "leave-by-test"
    assert len(spoken) == 1
    assert entry.runtime_data.runner._memory == memory_before


async def test_test_notification_finnish_and_channel_filter(
    hass: HomeAssistant, start: datetime
) -> None:
    sent = async_mock_service(hass, "notify", "phone")
    spoken = async_mock_service(hass, "tts", "say")
    entry = await _setup(
        hass, language="fi", speech_action=ANNOUNCE, phone_lead_min=0, speech_lead_min=0
    )

    phone_only = await hass.services.async_call(
        DOMAIN,
        "test_notification",
        {"channel": "phone", "entry_id": entry.entry_id},
        blocking=True,
        return_response=True,
    )
    assert phone_only["phone_status"] == "sent"
    assert phone_only["speech_status"] == "skipped"
    assert phone_only["title"].startswith("Leave-by-testi klo ")
    assert (len(sent), len(spoken)) == (1, 0)

    speech_only = await hass.services.async_call(
        DOMAIN,
        "test_notification",
        {"channel": "speech", "entry_id": entry.entry_id},
        blocking=True,
        return_response=True,
    )
    assert speech_only["phone_status"] == "skipped"
    assert speech_only["speech_status"] == "sent"
    assert (len(sent), len(spoken)) == (1, 1)


async def test_test_notification_reports_missing_and_failed_channels(
    hass: HomeAssistant, start: datetime
) -> None:
    _flaky_service(hass, "notify", "phone", failures=99)
    entry = await _setup(hass, speech_action=[], phone_lead_min=0, speech_lead_min=0)

    result = await hass.services.async_call(
        DOMAIN,
        "test_notification",
        {"entry_id": entry.entry_id},
        blocking=True,
        return_response=True,
    )
    assert result["phone_sent"] is False
    assert result["phone_status"] == "failed"
    assert result["speech_sent"] is False
    assert result["speech_status"] == "not_configured"


async def test_check_now_dry_run_reports_without_sending(
    hass: HomeAssistant, start: datetime
) -> None:
    sent = async_mock_service(hass, "notify", "phone")
    spoken = async_mock_service(hass, "tts", "say")
    # Set lead times so initial setup check does not send; then raise them via options-like data.
    entry = await _setup(
        hass, speech_action=ANNOUNCE, phone_lead_min=5, speech_lead_min=5, horizon_min=120
    )
    assert (len(sent), len(spoken)) == (0, 0)
    memory_before = dict(entry.runtime_data.runner._memory or {})

    waiting = await hass.services.async_call(
        DOMAIN,
        "check_now",
        {"dry_run": True, "entry_id": entry.entry_id},
        blocking=True,
        return_response=True,
    )
    assert waiting["dry_run"] is True
    assert waiting["skipped_reason"] is None
    assert waiting["events_checked"] == 1
    event_report = waiting["events"][0]
    assert event_report["status"] == "waiting"
    assert event_report["summary"] == "Dentist"
    assert event_report["prefer"] == "transit"
    assert event_report["travel_min"] == 20
    assert event_report["phone_due"] is False
    assert event_report["speech_due"] is False
    assert "Bus 55" in event_report["message"]
    assert (len(sent), len(spoken)) == (0, 0)
    assert entry.runtime_data.runner._memory == memory_before

    # Live run (dry_run=False) sends once a notification is due.
    hass.config_entries.async_update_entry(
        entry, options={"phone_lead_min": 60, "speech_lead_min": 60}
    )
    await hass.async_block_till_done()
    assert (len(sent), len(spoken)) == (1, 1)

    after_sent = await hass.services.async_call(
        DOMAIN,
        "check_now",
        {"dry_run": True, "entry_id": entry.entry_id},
        blocking=True,
        return_response=True,
    )
    assert after_sent["events"][0]["status"] == "already_sent"


async def test_check_now_reports_skipped_and_outside_horizon_and_error(
    hass: HomeAssistant, start: datetime, aioclient_mock: Any
) -> None:
    async_mock_service(hass, "notify", "phone")
    hass.states.async_set("person.x", "not_home")
    entry = await _setup(hass, person="person.x", require_home=True)

    skipped = await hass.services.async_call(
        DOMAIN,
        "check_now",
        {"entry_id": entry.entry_id},
        blocking=True,
        return_response=True,
    )
    assert skipped["skipped_reason"] == "person_not_home"
    assert skipped["events_checked"] == 0

    hass.states.async_set("person.x", "home")
    hass.config_entries.async_update_entry(entry, options={"horizon_min": 30})
    await hass.async_block_till_done()
    outside = await hass.services.async_call(
        DOMAIN,
        "check_now",
        {"entry_id": entry.entry_id},
        blocking=True,
        return_response=True,
    )
    assert outside["events"][0]["status"] == "outside_horizon"

    aioclient_mock.clear_requests()
    aioclient_mock.get(DIGITRANSIT_GEOCODE_URL, json={"features": []})
    hass.config_entries.async_update_entry(entry, options={"horizon_min": 120})
    await hass.async_block_till_done()
    errored = await hass.services.async_call(
        DOMAIN,
        "check_now",
        {"dry_run": True, "entry_id": entry.entry_id},
        blocking=True,
        return_response=True,
    )
    assert errored["events"][0]["status"] == "already_sent"

    # Fresh runner without saved failure memory reports the lookup error in dry_run.
    entry.runtime_data.runner._memory = {}
    errored = await hass.services.async_call(
        DOMAIN,
        "check_now",
        {"dry_run": True, "entry_id": entry.entry_id},
        blocking=True,
        return_response=True,
    )
    assert errored["events"][0]["status"] == "error"
    assert errored["events"][0]["error"] == "address_not_found"
    assert "address not found" in errored["events"][0]["message"]
    assert entry.runtime_data.runner._memory == {}


async def test_check_now_dry_run_due_and_live_run(hass: HomeAssistant, start: datetime) -> None:
    sent = async_mock_service(hass, "notify", "phone")
    spoken = async_mock_service(hass, "tts", "say")
    hass.states.async_set("person.x", "not_home")
    entry = await _setup(hass, person="person.x", require_home=True, speech_action=ANNOUNCE)
    assert (len(sent), len(spoken)) == (0, 0)

    # Person returns home; notifications are now due without any timer firing.
    hass.states.async_set("person.x", "home")
    dry = await hass.services.async_call(
        DOMAIN,
        "check_now",
        {"dry_run": True, "entry_id": entry.entry_id},
        blocking=True,
        return_response=True,
    )
    assert dry["events"][0]["status"] == "due"
    assert dry["events"][0]["phone_due"] is True
    assert dry["events"][0]["speech_due"] is True
    assert (len(sent), len(spoken)) == (0, 0)

    live = await hass.services.async_call(
        DOMAIN,
        "check_now",
        {"dry_run": False, "entry_id": entry.entry_id},
        blocking=True,
        return_response=True,
    )
    assert live["dry_run"] is False
    assert live["events"][0]["status"] == "sent"
    assert live["events"][0]["phone_sent"] is True
    assert live["events"][0]["speech_sent"] is True
    assert (len(sent), len(spoken)) == (1, 1)


@pytest.mark.parametrize(
    ("options", "helper", "bike_min"),
    [
        ({}, None, 20),
        ({"bike_factor": 0.7}, None, 14),
        ({"bike_factor": 0.7, "bike_factor_entity": "input_number.ebike"}, "0.5", 10),
        ({"bike_factor": 0.7, "bike_factor_entity": "input_number.ebike"}, "unknown", 14),
        ({"bike_factor": 0.7, "bike_factor_entity": "input_number.ebike"}, "0", 14),
    ],
)
async def test_bike_factor_in_action_and_alerts(
    hass: HomeAssistant, start: datetime, options: dict[str, Any], helper: str | None, bike_min: int
) -> None:
    """The factor from the options or a helper is used by the action and the calendar check."""
    if helper is not None:
        hass.states.async_set("input_number.ebike", helper)
    async_mock_service(hass, "notify", "phone")
    entry = await _setup(hass, always_bike_keywords="dentist", tag_transit="", **options)
    result = await hass.services.async_call(
        DOMAIN,
        "travel_time",
        {"address": "Mannerheimintie 1", "arrival": start.isoformat(), "prefer": "bike"},
        blocking=True,
        return_response=True,
    )
    assert result is not None
    assert result["bike_min"] == bike_min
    report = await entry.runtime_data.runner.async_check_now(dry_run=True)
    leave_at = start - timedelta(minutes=10 + bike_min)
    assert report["events"][0]["leave_at"] == dt_util.as_local(leave_at).strftime("%H:%M")


async def test_bike_factor_is_saved_from_the_options(hass: HomeAssistant, start: datetime) -> None:
    entry = await _setup(hass)
    for step, data in (
        ("notifications", {"bike_factor": 0.7}),
        ("helpers", {"bike_factor_entity": "input_number.ebike"}),
    ):
        flow = await hass.config_entries.options.async_init(entry.entry_id)
        flow = await hass.config_entries.options.async_configure(
            flow["flow_id"], {"next_step_id": step}
        )
        done = await hass.config_entries.options.async_configure(flow["flow_id"], data)
        assert done["type"] == "create_entry"
        await hass.async_block_till_done()
    assert entry.options["bike_factor"] == 0.7
    assert entry.options["bike_factor_entity"] == "input_number.ebike"


async def test_plans_the_trips_together(
    hass: HomeAssistant, aioclient_mock: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Three events that each need a trip are planned with one wait, not three.

    No freezer here on purpose: the count below needs the patched trip to sleep,
    and a frozen clock stops the event loop's own timers with it.
    """
    now = dt_util.now()
    hass.states.async_set("zone.home", "0", {"latitude": 60.2, "longitude": 24.9})
    aioclient_mock.get(
        DIGITRANSIT_GEOCODE_URL,
        json={"features": [{"geometry": {"coordinates": [24.94, 60.17]}}]},
    )
    itinerary = {
        "duration": 1200,
        "start": (now + timedelta(minutes=5)).isoformat(),
        "end": (now + timedelta(minutes=25)).isoformat(),
        "legs": [
            {
                "mode": "BUS",
                "from": {"name": "Home stop"},
                "route": {"shortName": "55"},
                "start": {"scheduledTime": (now + timedelta(minutes=5)).isoformat()},
            }
        ],
    }
    aioclient_mock.post(ROUTE_URL, json={"data": {"plan": {"itineraries": [itinerary]}}})

    events = [
        {
            "start": (now + timedelta(minutes=minutes)).isoformat(),
            "summary": f"Event {minutes}",
            "description": "#transit",
            "location": "Mannerheimintie 1",
        }
        for minutes in (45, 60, 75)
    ]

    async def get_events(call: ServiceCall) -> dict[str, Any]:
        return {"calendar.a": {"events": events}}

    hass.services.async_register(
        "calendar", "get_events", get_events, supports_response=SupportsResponse.ONLY
    )
    async_mock_service(hass, "notify", "phone")

    from custom_components.leave_by.api import DigitransitClient

    original = DigitransitClient.async_travel_time
    in_flight = {"now": 0, "peak": 0}

    async def counting(self: Any, *args: Any, **kwargs: Any) -> Any:
        in_flight["now"] += 1
        in_flight["peak"] = max(in_flight["peak"], in_flight["now"])
        try:
            await asyncio.sleep(0.02)
            return await original(self, *args, **kwargs)
        finally:
            in_flight["now"] -= 1

    monkeypatch.setattr(DigitransitClient, "async_travel_time", counting)

    entry = await _setup(hass)
    await _check(entry)

    assert in_flight["peak"] == 3
