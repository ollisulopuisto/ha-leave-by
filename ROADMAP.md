# Roadmap

## Done

- v26.10.06.1-3: YAML package and automation blueprint.
- v26.12.30.5: native integration with UI setup, `leave_by.travel_time` action, Finnish and English
  translations, brand icons, and HACS/hassfest/CI workflows. Not released yet.

## Known bugs (fix before the first release)

Reproduced in Home Assistant 2026.10.4:

- [ ] Announcement action receives the literal text `{{ message }}`: the action is passed to `Script`
      without validation, so its templates are never rendered (`scheduler.py`).
- [ ] A failed phone notification or announcement is recorded as sent and never retried
      (`scheduler.py`).
- [ ] Person and helper overrides cannot be cleared in the options, because the old value is the
      field's `default` instead of its `suggested_value` (`config_flow.py`).
- [ ] No tests load the integration in Home Assistant. Add `pytest-homeassistant-custom-component`
      tests covering the three bugs above.

## HACS default listing

- [ ] HACS and hassfest actions pass on `main`.
- [ ] Publish a full GitHub release (not only a tag) after those runs pass.
- [ ] Open a pull request to `hacs/default` with links to the release and both action runs.

## Not verified

- Live Digitransit calls from the integration (tests use mocked responses).
- The stated minimum version, Home Assistant 2026.3.0.

## Ideas

- Add `categories` to the manifest (for example `vehicles_transport.public_transport`).
