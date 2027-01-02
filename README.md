# ha-leave-by

Home Assistant custom integration for **"leave by" notifications for calendar events with a location.**
Finnish public transport (HSL / Waltti / nationwide via Digitransit) and bike, using the real timetable.

*Suomeksi: [README.fi.md](README.fi.md)*

What it does, every 5 minutes:

1. Finds upcoming events in your selected calendars that have a location (skips all-day events, online meetings, and anything you exclude).
2. Asks Digitransit for a public transport route and a bike route from `zone.home` arriving N minutes before the event.
3. Sends a **silent phone notification** and/or a **spoken announcement** a chosen number of minutes before it is time to leave:
   > *Dentist at 14:00* — Leave in 15 min (13:05). Bus 55 departs from Home stop at 13:23, trip 25 min, arrive 13:50.

Each notice is sent once (the phone notification is refreshed in place if the departure time moves). A notice that fails to send is retried at the next check, announcements at most three times. If route lookup fails (address not found, no route, or Digitransit error), a one-time silent notification alerts you so reminders never fail silently.

## Install with HACS / Marketplace

1. Get a free Digitransit API key: <https://digitransit.fi/en/developers/>.
2. In Home Assistant, open **HACS** (or **Marketplace**), add `https://github.com/ollisulopuisto/ha-leave-by` as a custom **Integration** repository (until listed in the default catalog), and install **Leave-by**.
3. Restart Home Assistant.
4. Go to **Settings → Devices & services → Add integration → Leave-by**.
5. Enter your Digitransit API key, choose router (`hsl`, `waltti`, or `finland`), language (`en` / `fi`), and calendars, then configure notifications and timing.

You can add multiple entries (for example, one per person). Each entry keeps its own persistent memory automatically.

## Configure

Open **Settings → Devices & services → Leave-by → Configure** to edit everything from the UI:

| Menu section | What |
|---|---|
| Calendars, router & presence | Digitransit router, message language, calendars, person + "only when home" |
| Notifications & timing | Phone `notify` service (empty = off), announcement action (`message` & `title` variables), lead times, arrival buffer, look-ahead horizon, bike time multiplier (0.7 for an e-bike) |
| Keywords & tags | Ignore locations, skip title substrings, exact title skip (splits on `/` for school subjects), always-bike / never-bike keywords, `#bike` / `#transit` tags |
| Helper entity overrides | Optional `input_number` / `number` / `input_text` entities that override fixed values from a dashboard |
| Update Digitransit API key | Replace and re-verify your API key |

Travel mode order: tag in the event > keyword lists > the faster of bike and transit.

## Actions

You can call these from **Developer tools → Actions**, automations, or scripts:

- **`leave_by.travel_time`** (with response): calculates transit and bike routes from `zone.home` for an `address` and `arrival` (optional `prefer`: `auto` | `bike` | `transit`, `router`, `entry_id`). Returns `transit_min`, `bike_min`, `best`, `travel_min`, `leave_at`, `leave_at_iso`, `arrive_at`, line and stop details (or `error`).
- **`leave_by.test_notification`**: sends a sample phone notification and/or announcement using your configured settings without touching notification memory (optional `channel`: `all` | `phone` | `speech`, `entry_id`). Optionally returns delivery status and rendered messages.
- **`leave_by.check_now`**: runs the calendar check immediately (optional `dry_run`: defaults to `true`, `entry_id`). In dry-run mode it reports what would be sent—including skipped reasons, route results, and preview messages—without sending notifications or changing memory.

## Legacy manual installation (package + blueprint)

The original YAML package ([packages/leave_by.yaml](packages/leave_by.yaml)) and automation blueprint ([blueprints/automation/leave_by/leave_by.yaml](blueprints/automation/leave_by/leave_by.yaml)) remain in the repository for users who prefer manual YAML setup:

1. Add `digitransit_api_key: <key>` to `secrets.yaml`.
2. Copy `packages/leave_by.yaml` to `<config>/packages/` (requires `homeassistant: packages: !include_dir_named packages`) and restart HA.
3. Copy `blueprints/automation/leave_by/leave_by.yaml` to `<config>/blueprints/automation/leave_by/`.
4. Settings → Automations → Create → Use blueprint → *Leave-by notifications*.

## Development & tests

```bash
uv sync --dev
uv run ruff format --check .
uv run ruff check .
uv run pytest
uv run python tests/test_blueprint.py
```

## Status

What is done, known bugs and what is left: [ROADMAP.md](ROADMAP.md). Released changes: [CHANGELOG.md](CHANGELOG.md).

## Notes

- Home location = `zone.home`.
- Requires Home Assistant 2026.3.0+ for local integration brand assets.
- Not affiliated with HSL / Digitransit. Data © their respective licences.
- Licensed under the [MIT License](LICENSE).
- Report problems through the [issue tracker](https://github.com/ollisulopuisto/ha-leave-by/issues).
