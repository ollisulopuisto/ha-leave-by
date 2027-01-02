# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Calendar Versioning (CalVer)](https://calver.org/) (`vYY.MM.DD.N`).

## [v27.01.02.1] - 2027-01-02

### Added
- Bike time multiplier (Notifications & timing), with an optional helper override: for example 0.7 for an e-bike. It is applied before the faster of bike and transit is chosen, in both calendar alerts and the `leave_by.travel_time` action. The default 1 keeps the route planner's estimate.

## [v26.12.31.7] - 2026-12-31

### Added
- `leave_by.test_notification` action to send a sample phone notification and/or spoken announcement using the configured language and actions without modifying notification memory.
- `leave_by.check_now` action (defaults to `dry_run: true`) to run a calendar check immediately and return diagnostic status, route details, and preview messages.

## [v26.12.31.1] - 2026-12-31

### Fixed
- Announcements now speak the actual message. Before, `{{ message }}` and `{{ title }}` were passed on as literal text.
- Phone notifications that fail to send are retried at every check until the event starts, including the notice about a failed route lookup. Failed announcements are tried at most three times.
- The phone notification is no longer skipped when the announcement lead time is longer than the phone lead time.
- Optional fields can be emptied in the options: person, phone notify service, keyword lists, tags and helper overrides. Before, the old value came back.

## [v26.12.30.5] - 2026-12-30

### Added
- Native Home Assistant custom integration under `custom_components/leave_by/` for HACS / Marketplace submission (no manual YAML package or blueprint import required).
- UI `ConfigFlow` (Digitransit API key validation, router, language, calendars, presence, notifications, timing) and menu-based `OptionsFlow` (including keyword filters, tags, optional helper entity overrides, and API key updates).
- `leave_by.travel_time` action returning transit and bike route options from `zone.home`.
- Persistent per-entry memory using Home Assistant `Store` with automatic 24-hour pruning (removes the 255-character `input_text` limit).
- One-time silent phone failure notification (guarded in memory) when geocoding, routing, or the Digitransit API fails, so missed reminders never fail silently.
- Finnish and English UI translations (`strings.json`, `translations/en.json`, `translations/fi.json`).
- Local brand assets (`brand/icon.png` 256×256 and `brand/icon@2x.png` 512×512).
- `hacs.json`, MIT `LICENSE`, `pyproject.toml`, offline unit tests (`tests/test_integration.py`), and GitHub Actions workflows for `hacs/action`, `hassfest`, `ruff`, and `pytest`.

### Fixed
- Departure-time countdown now uses full timezone-aware ISO datetimes instead of `today_at()`, avoiding midnight rollover bugs.
- Setup dialog links to the working Digitransit developer page in both languages (the Finnish link was a 404), and the texts now pass Home Assistant's hassfest validation.

### Known issues
- Announcement templates are not rendered, failed phone notifications are not retried, and some optional fields cannot be cleared. See [ROADMAP.md](ROADMAP.md).

## [v26.10.06.3] - 2026-10-06

### Added
- Optional helper entities override lead times, buffer, horizon and keyword lists (dashboard-editable).

## [v26.10.06.2] - 2026-10-06

### Added
- Added "skip titles exactly" input (e.g. school subjects).

## [v26.10.06.1] - 2026-10-06

### Added
- First version: package (Digitransit geocoding/routing, travel-time script) and a configurable blueprint
  (silent phone notice + spoken announcement, presence, keyword/tag mode selection, fi/en messages).
