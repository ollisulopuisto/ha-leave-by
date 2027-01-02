# Roadmap

## Done

- v26.10.06.1-3: YAML package and automation blueprint.
- v26.12.30.5: native integration with UI setup, `leave_by.travel_time` action, Finnish and English
  translations, brand icons, and HACS/hassfest/CI workflows. Not released yet.
- v26.12.31.1: announcement templates, retries of failed notifications and clearing of optional
  fields fixed. Tests now run the integration inside Home Assistant (checked on 2026.3.0 and
  2026.10.4). Not released yet.
- v27.01.02.1: bike time multiplier. Not released yet; not tried on a live Home Assistant.

## HACS default listing

- [ ] HACS and hassfest actions pass on `main`.
- [ ] Publish a full GitHub release (not only a tag) after those runs pass.
- [ ] Open a pull request to `hacs/default` with links to the release and both action runs.

## Not verified

- Live Digitransit calls from the integration (tests use mocked responses).
- The options and announcement in a real browser and on a real speaker.

## Ideas

- Optional spoken reminder when no route is found (now only the phone gets a notice).
- Add `categories` to the manifest (for example `vehicles_transport.public_transport`).
