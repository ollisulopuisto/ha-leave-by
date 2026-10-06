# ha-leave-by

Home Assistant: **"leave by" notifications for calendar events with a location.**
Finnish public transport (HSL / Waltti / nationwide via Digitransit) and bike, using the real timetable.

*Suomeksi: [README.fi.md](README.fi.md)*

What it does, every 5 minutes:

1. Finds events in your calendars that have a location (skips all-day events, online meetings, anything you exclude).
2. Asks Digitransit for a public transport route and a bike route from home that arrives N minutes before the event.
3. Sends a **silent phone notification** and/or a **spoken announcement** a chosen number of minutes before it is time to leave:
   > *Dentist at 14:00* — Leave in 15 min (13:05). Bus 55 departs from Home stop at 13:23, trip 25 min, arrive 13:50.

Each notice is sent once (the phone one is refreshed if the departure time moves).

## Install

1. Get a free Digitransit key: <https://digitransit.fi/en/developers/> and add to `secrets.yaml`:
   `digitransit_api_key: <key>`
2. Copy `packages/leave_by.yaml` to `<config>/packages/` (config needs `homeassistant: packages: !include_dir_named packages`). Restart HA.
3. Copy `blueprints/automation/leave_by/leave_by.yaml` to `<config>/blueprints/automation/leave_by/`.
4. Settings → Automations → Create → Use blueprint → *Leave-by notifications*.

## Customize (all in the blueprint form)

| Input | What |
|---|---|
| Calendars | which calendars to watch |
| Person + "only when home" | presence gating |
| Phone notification service | e.g. `mobile_app_my_phone`; empty = off |
| Announcement action | any action list, uses `{{ message }}`: `assist_satellite.announce`, `tts.speak`, ... |
| Lead times | minutes before leaving, separately for phone and announcement |
| Buffer | arrive N min before the event starts |
| Look ahead | only handle events starting within N min |
| Router | `hsl`, `waltti` or `finland` |
| Language | `en` / `fi` messages |
| Ignore locations / skip titles | comma separated keywords |
| Bike / no bike | keywords for title or location, and tags (`#bike`, `#transit`) you can write in the event itself |

Travel mode order: tag in the event > keyword lists > the faster of bike and transit.

You can run several automations (e.g. one per person); give each its own memory `input_text`
(copy `input_text.leave_by_memory` in the package).

## The script

`script.leave_by_travel_time` is usable on its own (`address`, `arrival`, `prefer`, `router`) and returns
`transit_min`, `bike_min`, `best`, `leave_at`, `arrive_at`, line and stop details.

## Tests

`python3 tests/test_blueprint.py` renders the templates offline.

## Notes

- Home location = `zone.home`.
- Needs a restart the first time (new `rest_command`s).
- Not affiliated with HSL / Digitransit. Data © their respective licences.
