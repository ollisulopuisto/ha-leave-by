"""Offline unit tests for the Leave-by custom integration and HACS metadata."""

from __future__ import annotations

import ast
import asyncio
import importlib.util
import json
import struct
import sys
import types
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
INTEGRATION_DIR = ROOT / "custom_components" / "leave_by"
HEL = ZoneInfo("Europe/Helsinki")


def _load_pure_module(name: str, path: Path) -> types.ModuleType:
    """Load an integration submodule without executing HA-dependent __init__.py."""
    pkg_name = "custom_components.leave_by"
    if "custom_components" not in sys.modules:
        parent = types.ModuleType("custom_components")
        parent.__path__ = [str(ROOT / "custom_components")]
        sys.modules["custom_components"] = parent
    if pkg_name not in sys.modules:
        pkg = types.ModuleType(pkg_name)
        pkg.__path__ = [str(INTEGRATION_DIR)]
        sys.modules[pkg_name] = pkg

    full_name = f"{pkg_name}.{name}"
    if full_name in sys.modules:
        return sys.modules[full_name]
    spec = importlib.util.spec_from_file_location(full_name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[full_name] = module
    spec.loader.exec_module(module)
    return module


def _ensure_aiohttp_stub() -> None:
    """Provide a minimal aiohttp.ClientTimeout stub when aiohttp is not installed."""
    if "aiohttp" in sys.modules:
        return
    try:
        import aiohttp  # noqa: F401
    except ImportError:
        stub = types.ModuleType("aiohttp")

        class _ClientTimeout:
            def __init__(self, total: float | None = None) -> None:
                self.total = total

        stub.ClientTimeout = _ClientTimeout  # type: ignore[attr-defined]
        sys.modules["aiohttp"] = stub


_ensure_aiohttp_stub()
_const = _load_pure_module("const", INTEGRATION_DIR / "const.py")
_logic = _load_pure_module("logic", INTEGRATION_DIR / "logic.py")
_api = _load_pure_module("api", INTEGRATION_DIR / "api.py")

DigitransitAuthError = _api.DigitransitAuthError
DigitransitClient = _api.DigitransitClient
DigitransitError = _api.DigitransitError
ERROR_ADDRESS_NOT_FOUND = _const.ERROR_ADDRESS_NOT_FOUND
ERROR_API_ERROR = _const.ERROR_API_ERROR
ERROR_NO_ROUTE = _const.ERROR_NO_ROUTE
build_failure_message = _logic.build_failure_message
build_trip_messages = _logic.build_trip_messages
event_memory_key = _logic.event_memory_key
filter_events = _logic.filter_events
normalize_notify_service = _logic.normalize_notify_service
parse_itinerary_result = _logic.parse_itinerary_result
parse_keywords = _logic.parse_keywords
prune_memory = _logic.prune_memory
resolve_mode_preference = _logic.resolve_mode_preference
slugify_key = _logic.slugify_key


def _png_dimensions(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", f"{path} is not a valid PNG"
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def _walk_keys(obj: Any, prefix: str = "") -> set[str]:
    keys: set[str] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            full = f"{prefix}.{k}" if prefix else k
            if isinstance(v, dict):
                keys.update(_walk_keys(v, full))
            else:
                keys.add(full)
    return keys


def _walk_strings(obj: Any) -> list[str]:
    found: list[str] = []
    if isinstance(obj, dict):
        for v in obj.values():
            found.extend(_walk_strings(v))
    elif isinstance(obj, str):
        found.append(obj)
    return found


# --- HACS / Hassfest metadata validation


def test_single_integration_directory() -> None:
    dirs = [p for p in (ROOT / "custom_components").iterdir() if p.is_dir()]
    assert [p.name for p in dirs] == ["leave_by"]


def test_hacs_json() -> None:
    hacs = json.loads((ROOT / "hacs.json").read_text())
    assert hacs["name"] == "Leave-by"
    assert hacs["country"] == ["FI"]
    assert hacs["homeassistant"] == "2026.3.0"
    assert hacs["render_readme"] is True


def test_manifest_json_hassfest_order_and_keys() -> None:
    manifest = json.loads((INTEGRATION_DIR / "manifest.json").read_text())
    keys = list(manifest.keys())
    assert keys[:2] == ["domain", "name"]
    assert keys[2:] == sorted(keys[2:]), "manifest.json keys after domain/name must be sorted"
    assert manifest["domain"] == "leave_by"
    assert manifest["config_flow"] is True
    for required in (
        "domain",
        "name",
        "codeowners",
        "documentation",
        "issue_tracker",
        "iot_class",
        "version",
    ):
        assert required in manifest and manifest[required]


def test_brand_icons() -> None:
    assert _png_dimensions(INTEGRATION_DIR / "brand" / "icon.png") == (256, 256)
    assert _png_dimensions(INTEGRATION_DIR / "brand" / "icon@2x.png") == (512, 512)


def test_translations_and_strings_consistency() -> None:
    strings = json.loads((INTEGRATION_DIR / "strings.json").read_text())
    en = json.loads((INTEGRATION_DIR / "translations" / "en.json").read_text())
    fi = json.loads((INTEGRATION_DIR / "translations" / "fi.json").read_text())

    assert en == strings
    assert _walk_keys(fi) == _walk_keys(strings)

    for label, data in (("strings.json", strings), ("en.json", en), ("fi.json", fi)):
        for text in _walk_strings(data):
            assert "{{" not in text and "}}" not in text, (
                f"Double braces are invalid ICU MessageFormat in {label}: {text!r}"
            )


def test_strings_use_placeholders_instead_of_urls() -> None:
    """Hassfest rejects URLs in strings; the config flow must supply them as placeholders."""
    paths = [INTEGRATION_DIR / "strings.json", *(INTEGRATION_DIR / "translations").glob("*.json")]
    for path in paths:
        data = json.loads(path.read_text())
        for text in _walk_strings(data):
            assert "://" not in text, f"URL in {path.name}: {text!r}"
        assert "{developer_url}" in data["config"]["step"]["user"]["description"], path.name

    tree = ast.parse((INTEGRATION_DIR / "config_flow.py").read_text())
    supplied: set[str] = set()
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        kwargs = {kw.arg: kw.value for kw in node.keywords}
        step_id = kwargs.get("step_id")
        placeholders = kwargs.get("description_placeholders")
        if (
            isinstance(step_id, ast.Constant)
            and step_id.value == "user"
            and isinstance(placeholders, ast.Dict)
        ):
            supplied = {key.value for key in placeholders.keys if isinstance(key, ast.Constant)}
    assert supplied == {"developer_url"}


def test_services_yaml_matches_translations() -> None:
    services = yaml.safe_load((INTEGRATION_DIR / "services.yaml").read_text())
    strings = json.loads((INTEGRATION_DIR / "strings.json").read_text())

    assert "travel_time" in services
    assert "travel_time" in strings["services"]
    for field in services["travel_time"]["fields"]:
        assert field in strings["services"]["travel_time"]["fields"]


def test_config_flow_steps_and_python_syntax() -> None:
    for py_file in INTEGRATION_DIR.glob("*.py"):
        ast.parse(py_file.read_text(), filename=str(py_file))

    strings = json.loads((INTEGRATION_DIR / "strings.json").read_text())
    tree = ast.parse((INTEGRATION_DIR / "config_flow.py").read_text())
    defined_config_steps = set(strings["config"]["step"].keys())
    defined_option_steps = set(strings["options"]["step"].keys())

    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in ("async_show_form", "async_show_menu")
        ):
            for kw in node.keywords:
                if kw.arg == "step_id" and isinstance(kw.value, ast.Constant):
                    step_id = kw.value.value
                    assert step_id in defined_config_steps | defined_option_steps


def test_license_exists() -> None:
    assert (ROOT / "LICENSE").is_file()


# --- Pure logic tests


def test_keyword_and_service_helpers() -> None:
    assert parse_keywords(" home, Zoom , , online ") == ["home", "zoom", "online"]
    assert parse_keywords("") == []
    assert parse_keywords(None) == []
    assert normalize_notify_service("notify.mobile_app_phone") == "mobile_app_phone"
    assert normalize_notify_service("mobile_app_phone") == "mobile_app_phone"
    assert normalize_notify_service("") == ""
    assert slugify_key("202610061400Dentist!") == "202610061400dentist"


def test_filter_events() -> None:
    agenda = {
        "calendar.main": {
            "events": [
                {
                    "summary": "Later",
                    "location": "Kamppi",
                    "start": "2026-10-06T16:00:00+03:00",
                },
                {
                    "summary": "Dentist",
                    "location": "Mannerheimintie 1",
                    "start": "2026-10-06T14:00:00+03:00",
                },
                {
                    "summary": "Zoom call",
                    "location": "zoom.us/j/123",
                    "start": "2026-10-06T11:00:00+03:00",
                },
                {
                    "summary": "School day",
                    "location": "Koulu",
                    "start": "2026-10-06T12:00:00+03:00",
                },
                {
                    "summary": "Matematiikka / Biologia",
                    "location": "Koulu",
                    "start": "2026-10-06T13:00:00+03:00",
                },
                {"summary": "All day", "location": "Helsinki", "start": "2026-10-06"},
                {"summary": "No place", "location": "", "start": "2026-10-06T10:00:00+03:00"},
            ]
        }
    }
    kept = filter_events(
        agenda,
        ignore_list=["zoom"],
        exclude_list=["school"],
        exact_list=["matematiikka", "biologia"],
    )
    assert [e["summary"] for e in kept] == ["Dentist", "Later"]


def test_resolve_mode_preference() -> None:
    base = {"summary": "Training", "location": "Stadium", "description": ""}
    assert resolve_mode_preference(base, [], [], "#bike", "#transit") == "auto"
    assert (
        resolve_mode_preference(
            {**base, "description": "#bike"}, ["stadium"], ["training"], "#bike", "#transit"
        )
        == "bike"
    )
    assert (
        resolve_mode_preference(
            {**base, "description": "#bike #transit"}, [], [], "#bike", "#transit"
        )
        == "transit"
    )
    assert (
        resolve_mode_preference(base, ["stadium"], ["training"], "#bike", "#transit") == "transit"
    )
    assert resolve_mode_preference(base, ["stadium"], [], "#bike", "#transit") == "bike"


def test_parse_itinerary_result_and_midnight_rollover() -> None:
    # Event arrives 00:15 next day; transit starts 23:40 previous day
    arrival = datetime(2026, 10, 7, 0, 15, tzinfo=HEL)
    transit_resp = {
        "data": {
            "plan": {
                "itineraries": [
                    {
                        "duration": 1500,
                        "start": "2026-10-06T23:40:00+03:00",
                        "end": "2026-10-07T00:05:00+03:00",
                        "legs": [
                            {"mode": "WALK", "from": {"name": "Home"}, "route": None},
                            {
                                "mode": "BUS",
                                "from": {"name": "Home stop"},
                                "start": {"scheduledTime": "2026-10-06T23:43:00+03:00"},
                                "route": {"shortName": "55"},
                            },
                        ],
                    }
                ]
            }
        }
    }
    bike_resp = {"data": {"plan": {"itineraries": [{"duration": 1800}]}}}

    res = parse_itinerary_result(arrival, transit_resp, bike_resp, "auto", 60.17, 24.94)
    assert res["best"] == "transit"
    assert res["transit_min"] == 25
    assert res["bike_min"] == 30
    assert res["leave_at"] == "23:40"
    assert res["leave_at_iso"] == "2026-10-06T23:40:00+03:00"
    assert res["transit_departs_at"] == "23:43"
    assert res["transit_line"] == "55"
    assert res["transit_stop"] == "Home stop"

    # Prefer bike overrides faster transit
    bike_pref = parse_itinerary_result(arrival, transit_resp, bike_resp, "bike", 60.17, 24.94)
    assert bike_pref["best"] == "bike"
    assert bike_pref["leave_at"] == "23:45"

    # Both missing returns no_route
    empty = parse_itinerary_result(arrival, None, None, "auto", 60.17, 24.94)
    assert empty["error"] == ERROR_NO_ROUTE


def test_messages_en_and_fi() -> None:
    start = datetime(2026, 10, 6, 14, 0, tzinfo=HEL)
    event = {"summary": "Dentist", "location": "Mannerheimintie 1"}
    trip = {
        "best": "transit",
        "travel_min": 25,
        "leave_at": "13:20",
        "arrive_at": "13:50",
        "transit_line": "55",
        "transit_vehicle": "BUS",
        "transit_stop": "Home stop",
        "transit_departs_at": "13:23",
    }
    title, msg, speech = build_trip_messages(event, start, trip, 10, "en")
    assert title == "Dentist at 14:00"
    assert msg == (
        "Leave in 10 min (13:20). "
        "Bus 55 departs from Home stop at 13:23, trip 25 min, arrive 13:50."
    )
    assert speech.endswith("Time to leave in 10 minutes.")

    fi_title, fi_msg, fi_speech = build_trip_messages(event, start, trip, 0, "fi")
    assert fi_title == "Dentist klo 14:00"
    assert fi_msg.startswith("Lähde nyt (13:20). Bussi 55 lähtee pysäkiltä Home stop 13:23")
    assert fi_speech.endswith("Lähde nyt.")

    bike_trip = {**trip, "best": "bike", "transit_line": None}
    _, bike_msg, _ = build_trip_messages(event, start, bike_trip, 65, "en")
    assert bike_msg == "Leave in 1 h 5 min (13:20). By bike, trip 25 min, arrive 13:50."

    fail_title, fail_msg = build_failure_message(event, start, ERROR_ADDRESS_NOT_FOUND, "en")
    assert fail_title == "Dentist at 14:00"
    assert "Mannerheimintie 1" in fail_msg
    assert "address not found" in fail_msg

    _, fi_fail_msg = build_failure_message(event, start, ERROR_NO_ROUTE, "fi")
    assert "reittiä ei löytynyt" in fi_fail_msg


def test_memory_key_and_pruning() -> None:
    now = datetime(2026, 10, 6, 12, 0, tzinfo=HEL)
    key = event_memory_key(now, "Very Long Event Title")
    assert key == "202610061200Very Long "

    memory = {
        "fresh": (now - timedelta(hours=2)).isoformat(),
        "stale": (now - timedelta(hours=30)).isoformat(),
        "bad": "not-a-timestamp",
    }
    pruned = prune_memory(memory, now, max_age_hours=24)
    assert list(pruned.keys()) == ["fresh"]


# --- API client tests


class _FakeResponse:
    def __init__(self, status: int, payload: dict[str, Any]) -> None:
        self.status = status
        self._payload = payload

    async def json(self) -> dict[str, Any]:
        return self._payload

    async def __aenter__(self) -> _FakeResponse:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None


class _FakeSession:
    def __init__(
        self, get_resp: _FakeResponse, post_resps: list[_FakeResponse | Exception]
    ) -> None:
        self._get_resp = get_resp
        self._post_resps = list(post_resps)
        self.timeouts: list[Any] = []

    def get(self, *args: Any, **kwargs: Any) -> _FakeResponse:
        self.timeouts.append(kwargs.get("timeout"))
        return self._get_resp

    def post(self, *args: Any, **kwargs: Any) -> _FakeResponse:
        self.timeouts.append(kwargs.get("timeout"))
        item = self._post_resps.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def test_api_validate_key_auth_error() -> None:
    session = _FakeSession(_FakeResponse(401, {}), [])
    client = DigitransitClient(session=session, api_key="bad")
    with pytest.raises(DigitransitAuthError):
        asyncio.run(client.async_validate_key())


def test_api_travel_time_address_not_found() -> None:
    session = _FakeSession(_FakeResponse(200, {"features": []}), [])
    client = DigitransitClient(session=session, api_key="ok")
    res = asyncio.run(
        client.async_travel_time("Nowhere", datetime(2026, 10, 6, 14, 0, tzinfo=HEL), 60.17, 24.94)
    )
    assert res == {"error": ERROR_ADDRESS_NOT_FOUND}


def test_api_travel_time_partial_and_total_failure() -> None:
    geo_ok = _FakeResponse(200, {"features": [{"geometry": {"coordinates": [24.94, 60.17]}}]})
    bike_ok = _FakeResponse(200, {"data": {"plan": {"itineraries": [{"duration": 900}]}}})

    # One route errors, other still succeeds
    session_partial = _FakeSession(geo_ok, [_FakeResponse(500, {}), bike_ok])
    client_partial = DigitransitClient(session=session_partial, api_key="ok")
    res = asyncio.run(
        client_partial.async_travel_time(
            "Kamppi", datetime(2026, 10, 6, 14, 0, tzinfo=HEL), 60.17, 24.94
        )
    )
    assert res["best"] == "bike"
    assert res["bike_min"] == 15
    assert res["transit_min"] is None

    # Both routes error -> ERROR_API_ERROR
    session_fail = _FakeSession(geo_ok, [_FakeResponse(502, {}), DigitransitError("boom")])
    client_fail = DigitransitClient(session=session_fail, api_key="ok")
    res_fail = asyncio.run(
        client_fail.async_travel_time(
            "Kamppi", datetime(2026, 10, 6, 14, 0, tzinfo=HEL), 60.17, 24.94
        )
    )
    assert res_fail["error"] == ERROR_API_ERROR
    assert all(hasattr(t, "total") and t.total > 0 for t in session_fail.timeouts)

    # One route errors + other returns empty itineraries -> ERROR_API_ERROR (not no_route)
    empty_ok = _FakeResponse(200, {"data": {"plan": {"itineraries": []}}})
    session_mixed = _FakeSession(geo_ok, [_FakeResponse(503, {}), empty_ok])
    client_mixed = DigitransitClient(session=session_mixed, api_key="ok")
    res_mixed = asyncio.run(
        client_mixed.async_travel_time(
            "Kamppi", datetime(2026, 10, 6, 14, 0, tzinfo=HEL), 60.17, 24.94
        )
    )
    assert res_mixed["error"] == ERROR_API_ERROR
