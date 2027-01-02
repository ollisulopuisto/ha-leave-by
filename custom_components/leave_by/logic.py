"""Pure Python logic for Leave-by event filtering, routing parsing, and messaging."""

from __future__ import annotations

import math
import re
from datetime import datetime, timedelta
from typing import Any

from .const import ERROR_ADDRESS_NOT_FOUND, ERROR_API_ERROR, ERROR_NO_ROUTE

WORDS: dict[str, dict[str, Any]] = {
    "en": {
        "leave_in": "Leave in {t} ({at}).",
        "leave_now": "Leave now ({at}).",
        "line": "{vehicle} {line} departs from {stop} at {departs}, trip {dur}, arrive {arrive}.",
        "bike": "By bike, trip {dur}, arrive {arrive}.",
        "starts": "{title} starts at {start}.",
        "speak_in": "Time to leave in {t}.",
        "speak_now": "Leave now.",
        "title": "{title} at {start}",
        "fail_message": (
            "Could not calculate travel time to {location} ({reason}). "
            "Check the address or plan your trip manually."
        ),
        "reasons": {
            ERROR_ADDRESS_NOT_FOUND: "address not found",
            ERROR_NO_ROUTE: "no route found",
            ERROR_API_ERROR: "Digitransit API error",
        },
        "h": "h",
        "min": "min",
        "hour_one": "hour",
        "hour_many": "hours",
        "minute_one": "minute",
        "minute_many": "minutes",
        "vehicles": {
            "BUS": "Bus",
            "TRAM": "Tram",
            "SUBWAY": "Metro",
            "RAIL": "Train",
            "FERRY": "Ferry",
        },
        "test_summary": "Leave-by test",
        "test_stop": "Test stop",
    },
    "fi": {
        "leave_in": "Lähde {t} päästä ({at}).",
        "leave_now": "Lähde nyt ({at}).",
        "line": (
            "{vehicle} {line} lähtee pysäkiltä {stop} {departs}, matka {dur}, perillä {arrive}."
        ),
        "bike": "Pyörällä, matka {dur}, perillä {arrive}.",
        "starts": "{title} alkaa kello {start}.",
        "speak_in": "Lähtöön {t}.",
        "speak_now": "Lähde nyt.",
        "title": "{title} klo {start}",
        "fail_message": (
            "Matka-aikaa kohteeseen {location} ei voitu laskea ({reason}). "
            "Tarkista osoite tai suunnittele matka käsin."
        ),
        "reasons": {
            ERROR_ADDRESS_NOT_FOUND: "osoitetta ei löytynyt",
            ERROR_NO_ROUTE: "reittiä ei löytynyt",
            ERROR_API_ERROR: "Digitransit-virhe",
        },
        "h": "h",
        "min": "min",
        "hour_one": "tunti",
        "hour_many": "tuntia",
        "minute_one": "minuutti",
        "minute_many": "minuuttia",
        "vehicles": {
            "BUS": "Bussi",
            "TRAM": "Raitiovaunu",
            "SUBWAY": "Metro",
            "RAIL": "Juna",
            "FERRY": "Lautta",
        },
        "test_summary": "Leave-by-testi",
        "test_stop": "Testipysäkki",
    },
}


def get_words(language: str) -> dict[str, Any]:
    """Return localization strings for the given language code."""
    return WORDS.get(language, WORDS["en"])


def parse_keywords(raw: str | None) -> list[str]:
    """Split a comma-separated keyword string into normalized lowercase items."""
    if not raw:
        return []
    return [item.strip().lower() for item in str(raw).split(",") if item.strip()]


def normalize_notify_service(raw: str | None) -> str:
    """Return the notify service name without a leading 'notify.' prefix."""
    if not raw:
        return ""
    service = str(raw).strip()
    if service.startswith("notify."):
        return service.removeprefix("notify.")
    return service


def filter_events(
    agenda: dict[str, Any],
    ignore_list: list[str],
    exclude_list: list[str],
    exact_list: list[str],
) -> list[dict[str, Any]]:
    """Return timed events with a non-ignored location, sorted by start time."""
    kept: list[dict[str, Any]] = []
    for cal_data in agenda.values():
        if not isinstance(cal_data, dict):
            continue
        for event in cal_data.get("events", []):
            place = str(event.get("location") or "").strip().lower()
            name = str(event.get("summary") or "").lower()
            start = str(event.get("start") or "")
            if not place or "T" not in start:
                continue
            if any(ignored in place for ignored in ignore_list):
                continue
            if any(excluded in name for excluded in exclude_list):
                continue
            if any(part.strip() in exact_list for part in name.split("/")):
                continue
            kept.append(event)
    return sorted(kept, key=lambda item: str(item.get("start") or ""))


def resolve_mode_preference(
    event: dict[str, Any],
    bike_list: list[str],
    nobike_list: list[str],
    tag_bike: str,
    tag_transit: str,
) -> str:
    """Determine travel mode preference: event tag > keyword list > auto."""
    summary = str(event.get("summary") or "")
    description = str(event.get("description") or "")
    location = str(event.get("location") or "")

    tags = f"{summary} {description}".lower()
    hay = f"{summary} {location}".lower()

    if tag_transit and tag_transit.lower() in tags:
        return "transit"
    if tag_bike and tag_bike.lower() in tags:
        return "bike"
    if any(kw in hay for kw in nobike_list):
        return "transit"
    if any(kw in hay for kw in bike_list):
        return "bike"
    return "auto"


def event_memory_key(start_local: datetime, summary: str) -> str:
    """Build a stable memory key for a calendar event instance."""
    return f"{start_local.strftime('%Y%m%d%H%M')}{summary[:10]}"


def slugify_key(value: str) -> str:
    """Convert a string into a notification-tag-safe slug."""
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def format_duration(minutes: int, words: dict[str, Any]) -> str:
    """Format duration compactly for phone notifications (e.g. '1 h 15 min')."""
    if minutes >= 60:
        hours, mins = divmod(minutes, 60)
        if mins:
            return f"{hours} {words['h']} {mins} {words['min']}"
        return f"{hours} {words['h']}"
    return f"{minutes} {words['min']}"


def format_speech_duration(minutes: int, words: dict[str, Any]) -> str:
    """Format duration naturally for spoken announcements."""
    if minutes >= 60:
        hours, mins = divmod(minutes, 60)
        hour_word = words["hour_one"] if hours == 1 else words["hour_many"]
        if mins:
            min_word = words["minute_one"] if mins == 1 else words["minute_many"]
            return f"{hours} {hour_word} {mins} {min_word}"
        return f"{hours} {hour_word}"
    min_word = words["minute_one"] if minutes == 1 else words["minute_many"]
    return f"{minutes} {min_word}"


def build_trip_messages(
    event: dict[str, Any],
    start_local: datetime,
    trip: dict[str, Any],
    until_leave: int,
    language: str,
) -> tuple[str, str, str]:
    """Build (title, phone_message, speech_message) for a planned trip."""
    w = get_words(language)
    summary = str(event.get("summary") or "")
    start_hm = start_local.strftime("%H:%M")

    title = w["title"].format(title=summary, start=start_hm)
    travel_min = int(trip.get("travel_min") or 0)
    trip_text = format_duration(travel_min, w)

    route_text = ""
    if trip.get("best") == "transit" and trip.get("transit_line"):
        vehicle_code = str(trip.get("transit_vehicle") or "")
        vehicle = w["vehicles"].get(vehicle_code, vehicle_code)
        route_text = w["line"].format(
            vehicle=vehicle,
            line=trip["transit_line"],
            stop=trip.get("transit_stop") or "",
            departs=trip.get("transit_departs_at") or "",
            dur=trip_text,
            arrive=trip.get("arrive_at") or "",
        )
    elif trip.get("best") == "bike":
        route_text = w["bike"].format(
            dur=trip_text,
            arrive=trip.get("arrive_at") or "",
        )

    leave_at = trip.get("leave_at") or ""
    if until_leave > 0:
        leave_part = w["leave_in"].format(t=format_duration(until_leave, w), at=leave_at)
        speak_part = w["speak_in"].format(t=format_speech_duration(until_leave, w))
    else:
        leave_part = w["leave_now"].format(at=leave_at)
        speak_part = w["speak_now"]

    message = f"{leave_part} {route_text}".strip()
    speech = (
        f"{w['starts'].format(title=summary, start=start_hm)} {route_text} {speak_part}".strip()
    )
    return title, message, speech


def build_failure_message(
    event: dict[str, Any],
    start_local: datetime,
    error_code: str,
    language: str,
) -> tuple[str, str]:
    """Build (title, message) for a one-time route lookup failure notification."""
    w = get_words(language)
    summary = str(event.get("summary") or "")
    location = str(event.get("location") or "").strip()
    start_hm = start_local.strftime("%H:%M")

    title = w["title"].format(title=summary, start=start_hm)
    reason = w["reasons"].get(error_code, error_code)
    message = w["fail_message"].format(location=location, reason=reason)
    return title, message


def build_test_messages(now_local: datetime, language: str) -> tuple[str, str, str]:
    """Build sample (title, phone_message, speech_message) for testing notifications."""
    w = get_words(language)
    start_local = now_local + timedelta(minutes=50)
    event = {"summary": w["test_summary"]}
    trip = {
        "best": "transit",
        "travel_min": 20,
        "leave_at": (now_local + timedelta(minutes=20)).strftime("%H:%M"),
        "arrive_at": (start_local - timedelta(minutes=10)).strftime("%H:%M"),
        "transit_line": "55",
        "transit_vehicle": "BUS",
        "transit_stop": w["test_stop"],
        "transit_departs_at": (now_local + timedelta(minutes=22)).strftime("%H:%M"),
    }
    return build_trip_messages(event, start_local, trip, until_leave=20, language=language)


def prune_memory(
    memory: dict[str, str],
    now: datetime,
    max_age_hours: int = 24,
) -> dict[str, str]:
    """Drop memory entries older than max_age_hours or with unparseable timestamps."""
    cutoff = now - timedelta(hours=max_age_hours)
    cleaned: dict[str, str] = {}
    for key, ts_raw in memory.items():
        try:
            ts = datetime.fromisoformat(ts_raw)
        except (TypeError, ValueError):
            continue
        if ts.tzinfo is None and now.tzinfo is not None:
            ts = ts.replace(tzinfo=now.tzinfo)
        if ts >= cutoff:
            cleaned[key] = ts_raw
    return cleaned


def _extract_first_itinerary(response: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(response, dict):
        return None
    itineraries = response.get("data", {}).get("plan", {}).get("itineraries") or []
    return itineraries[0] if itineraries else None


def _parse_iso_to_local(value: str | None, tz: Any) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=tz)
    return dt.astimezone(tz)


def parse_itinerary_result(
    arrival_local: datetime,
    transit_response: dict[str, Any] | None,
    bike_response: dict[str, Any] | None,
    prefer: str,
    dest_lat: float,
    dest_lon: float,
    bike_factor: float = 1.0,
) -> dict[str, Any]:
    """Combine Digitransit transit and bike responses into a structured result dict.

    `bike_factor` scales the bike time, for example 0.7 for an e-bike.
    """
    tz = arrival_local.tzinfo

    t_itin = _extract_first_itinerary(transit_response)
    b_itin = _extract_first_itinerary(bike_response)

    transit_min = (
        math.ceil(int(t_itin["duration"]) / 60) if t_itin and "duration" in t_itin else None
    )
    bike_min = (
        math.ceil(round(int(b_itin["duration"]) * bike_factor / 60, 6))
        if b_itin and "duration" in b_itin
        else None
    )

    if transit_min is None and bike_min is None:
        return {
            "error": ERROR_NO_ROUTE,
            "dest_lat": dest_lat,
            "dest_lon": dest_lon,
        }

    if prefer == "bike" and bike_min is not None:
        best = "bike"
    elif (prefer == "transit" and transit_min is not None) or bike_min is None:
        best = "transit"
    elif transit_min is None or bike_min <= transit_min:
        best = "bike"
    else:
        best = "transit"

    travel_min = bike_min if best == "bike" else transit_min

    t_leg = None
    if t_itin:
        non_walk = [leg for leg in t_itin.get("legs", []) if leg.get("mode") != "WALK"]
        if non_walk:
            t_leg = non_walk[0]

    t_start_dt = _parse_iso_to_local(t_itin.get("start") if t_itin else None, tz)
    t_end_dt = _parse_iso_to_local(t_itin.get("end") if t_itin else None, tz)
    t_dep_dt = _parse_iso_to_local(
        (t_leg.get("start") or {}).get("scheduledTime") if t_leg else None,
        tz,
    )
    b_leave_dt = arrival_local - timedelta(minutes=bike_min) if bike_min is not None else None

    if best == "transit":
        leave_dt = t_start_dt
        arrive_dt = t_end_dt
    else:
        leave_dt = b_leave_dt
        arrive_dt = arrival_local

    route = t_leg.get("route") if t_leg else None
    transit_line = str(route["shortName"]) if route and route.get("shortName") is not None else None

    return {
        "transit_min": transit_min,
        "bike_min": bike_min,
        "best": best,
        "travel_min": travel_min,
        "leave_at": leave_dt.strftime("%H:%M") if leave_dt else None,
        "leave_at_iso": leave_dt.isoformat() if leave_dt else None,
        "arrive_at": arrive_dt.strftime("%H:%M") if arrive_dt else None,
        "transit_leave_at": t_start_dt.strftime("%H:%M") if t_start_dt else None,
        "transit_departs_at": t_dep_dt.strftime("%H:%M") if t_dep_dt else None,
        "transit_arrives_at": t_end_dt.strftime("%H:%M") if t_end_dt else None,
        "transit_line": transit_line,
        "transit_vehicle": t_leg.get("mode") if t_leg else None,
        "transit_stop": (t_leg.get("from") or {}).get("name") if t_leg else None,
        "bike_leave_at": b_leave_dt.strftime("%H:%M") if b_leave_dt else None,
        "dest_lat": dest_lat,
        "dest_lon": dest_lon,
    }
