#!/usr/bin/env python3
"""Renders the blueprint's templates offline (no Home Assistant) and checks the user-visible output.

Run:  python3 tests/test_blueprint.py   (needs pyyaml, jinja2)   0 = OK
"""

import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml
from jinja2 import Environment

ROOT = Path(__file__).resolve().parent.parent
HEL = ZoneInfo("Europe/Helsinki")
NOW = datetime(2026, 10, 6, 9, 10, tzinfo=HEL)

yaml.add_multi_constructor("!input", lambda l, s, n: f"<<{s}>>", yaml.SafeLoader)
yaml.add_constructor("!secret", lambda l, n: "x", yaml.SafeLoader)
bp = yaml.safe_load((ROOT / "blueprints/automation/leave_by/leave_by.yaml").read_text())
pkg = yaml.safe_load((ROOT / "packages/leave_by.yaml").read_text())

env = Environment()
env.globals.update(
    now=lambda: NOW,
    as_datetime=datetime.fromisoformat,
    timedelta=timedelta,
    today_at=lambda h: datetime.combine(NOW.date(), datetime.strptime(h, "%H:%M").time(), HEL),
    has_value=lambda e: False,
    states=lambda e: "",
)
env.filters["as_local"] = lambda d: d.astimezone(HEL)
env.filters["as_timestamp"] = lambda d: d.timestamp()
env.filters["timestamp_custom"] = lambda t, f: datetime.fromtimestamp(t, HEL).strftime(f)
env.filters["int"] = lambda v, d=0: int(float(v)) if v not in (None, "", "None") else d
env.filters["slugify"] = lambda v: "".join(c if c.isalnum() else "_" for c in str(v).lower())
env.filters["round"] = lambda v, p=0, m="common": round(v, p)

fails = []


def check(name, got, want):
    if got != want:
        fails.append(f"{name}: got {got!r}, want {want!r}")


def render(t, **ctx):
    return env.from_string(t).render(**ctx).strip()


# --- structure
check("trigger", bp["triggers"][0]["minutes"], "/5")
for need in (
    "calendars",
    "person",
    "notify_service",
    "speech_action",
    "phone_lead_min",
    "speech_lead_min",
    "buffer_min",
    "horizon_min",
    "exclude_exact",
    "ignore_entity",
    "always_bike_entity",
    "never_bike_entity",
    "phone_lead_entity",
    "speech_lead_entity",
    "buffer_entity",
    "horizon_entity",
    "router",
    "language",
    "ignore_locations",
    "exclude_keywords",
):
    check(f"input {need}", need in bp["blueprint"]["input"], True)
check("package script", "leave_by_travel_time" in pkg["script"], True)
check("package rest", sorted(pkg["rest_command"]), ["leave_by_geocode", "leave_by_route"])

# --- number helpers override the fixed inputs when set
bv = bp["variables"]
check(
    "lead from helper",
    render(
        bv["phone_lead"],
        phone_lead_entity="input_number.p",
        phone_lead_fixed=15,
        states=lambda e: "20.0",
        has_value=lambda e: True,
    ),
    "20",
)
check(
    "lead fixed when no helper",
    render(
        bv["phone_lead"],
        phone_lead_entity="",
        phone_lead_fixed=15,
        states=lambda e: "20.0",
        has_value=lambda e: True,
    ),
    "15",
)
check(
    "helper unavailable falls back",
    render(
        bv["phone_lead"],
        phone_lead_entity="input_number.p",
        phone_lead_fixed=15,
        states=lambda e: "unavailable",
        has_value=lambda e: False,
    ),
    "15",
)

check(
    "text from helper",
    render(
        bv["ignore_raw"],
        ignore_entity="input_text.i",
        ignore_raw_fixed="zoom",
        states=lambda e: "home, zoom",
        has_value=lambda e: True,
    ),
    "home, zoom",
)
check(
    "text fixed",
    render(
        bv["ignore_raw"],
        ignore_entity="",
        ignore_raw_fixed="zoom",
        states=lambda e: "x",
        has_value=lambda e: True,
    ),
    "zoom",
)

# --- event filter
v = bp["actions"][1]["variables"]["events"]
ev = lambda s, loc, start="2026-10-06T14:00:00+03:00": {
    "summary": s,
    "location": loc,
    "start": start,
}
agenda = {
    "calendar.a": {
        "events": [
            ev("Dentist", "Mannerheimintie 1"),
            ev("Zoom call", "zoom.us/j/1"),
            ev("School day", "Koulu"),
            ev("Matematiikka / Biologia", "Koulu"),
            ev("All day", "X", "2026-10-06"),
            ev("Home thing", ""),
        ]
    }
}
out = render(
    v,
    agenda=agenda,
    ignore_list=["zoom"],
    exclude_list=["school"],
    exact_list=["matematiikka", "biologia"],
)
check("exact", "Matematiikka" not in out, True)
check(
    "filter",
    "Dentist" in out
    and "Zoom" not in out
    and "School" not in out
    and "All day" not in out
    and "Home" not in out,
    True,
)

# --- message building (variables of the per-event step)
rep = bp["actions"][2]["repeat"]["sequence"]
pre = rep[0]["variables"]
post = rep[1]["then"][1]["variables"]
item = {
    "summary": "Dentist",
    "location": "Mannerheimintie 1",
    "description": "",
    "start": "2026-10-06T14:00:00+03:00",
}
trip = {
    "best": "transit",
    "travel_min": 25,
    "leave_at": "09:20",
    "arrive_at": "13:50",
    "transit_line": "55",
    "transit_vehicle": "BUS",
    "transit_stop": "Home stop",
    "transit_departs_at": "13:23",
}
words = bp["variables"]["words"]
ctx = dict(
    repeat={"item": item},
    trip=trip,
    phone_lead=15,
    speech_lead=15,
    notify_service="mobile_app_x",
    person="",
    remembered="",
    key="14:00Dentist",
    w=words["en"],
    buffer=10,
    horizon=300,
    nobike_list=[],
    bike_list=[],
    tag_bike="#bike",
    tag_transit="#transit",
)
ctx["start_dt"] = datetime.fromisoformat(item["start"])
ctx["start_hm"] = render(pre["start_hm"], **ctx)
ctx["until_start"] = int(render(pre["until_start"], **ctx))
check("start_hm", ctx["start_hm"], "14:00")
check("mode auto", render(pre["mode_pref"], **ctx), "auto")
check(
    "mode tag",
    render(pre["mode_pref"], **{**ctx, "repeat": {"item": {**item, "description": "#bike"}}}),
    "bike",
)
check(
    "mode no-bike keyword",
    render(pre["mode_pref"], **{**ctx, "nobike_list": ["mannerheim"]}),
    "transit",
)
check("handle in horizon", render(pre["handle"], **ctx), "True")
check("handle outside horizon", render(pre["handle"], **{**ctx, "horizon": 120}), "False")
check(
    "handle already announced",
    render(pre["handle"], **{**ctx, "remembered": "S|14:00Dentist,"}),
    "False",
)
ctx["until_leave"] = int(render(post["until_leave"], **ctx))
check("until_leave", ctx["until_leave"], 10)
for k in ("until_leave_text", "until_leave_speech", "trip_text"):
    ctx[k] = render(post[k], **ctx)
check("leave text", ctx["until_leave_text"], "10 min")
check("phone due", render(post["phone_due"], **ctx), "True")
check(
    "phone not twice",
    render(post["phone_due"], **{**ctx, "remembered": "P|14:00Dentist|09:20,"}),
    "False",
)
ctx["title"] = render(post["title"], **ctx)
ctx["route_text"] = render(post["route_text"], **ctx)
check("title", ctx["title"], "Dentist at 14:00")
check(
    "route", ctx["route_text"], "Bus 55 departs from Home stop at 13:23, trip 25 min, arrive 13:50."
)
check("message", render(post["message"], **ctx), "Leave in 10 min (09:20). " + ctx["route_text"])
check(
    "speech",
    render(post["speech"], **ctx),
    "Dentist starts at 14:00. " + ctx["route_text"] + " Time to leave in 10 minutes.",
)
fi = {**ctx, "w": words["fi"]}
fi["trip_text"] = "25 min"
fi["route_text"] = render(post["route_text"], **fi)
check(
    "fi route",
    fi["route_text"],
    "Bussi 55 lähtee pysäkiltä Home stop 13:23, matka 25 min, perillä 13:50.",
)
check("fi title", render(post["title"], **fi), "Dentist klo 14:00")
bike = {**ctx, "trip": {**trip, "best": "bike", "transit_line": None}}
check("bike route", render(post["route_text"], **bike), "By bike, trip 25 min, arrive 13:50.")
late = {**ctx, "until_leave": 0}
check("leave now", render(post["message"], **late).startswith("Leave now (09:20)."), True)

for f in fails:
    print("FAIL", f)
print("OK" if not fails else f"{len(fails)} failed")
sys.exit(1 if fails else 0)
