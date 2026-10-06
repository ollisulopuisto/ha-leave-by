# ha-leave-by

Home Assistant: **"lähde viimeistään" -ilmoitukset kalenteritapahtumille, joilla on sijainti.**
Joukkoliikenne (HSL / Waltti / koko Suomi, Digitransit) ja pyörä oikean aikataulun mukaan.

*In English: [README.md](README.md)*

Joka 5. minuutti:

1. Etsii kalentereista tapahtumat, joilla on sijainti (ei koko päivän tapahtumia, ei etäkokouksia, ei sulkemiasi).
2. Kysyy Digitransitilta joukkoliikenne- ja pyöräreitin kotoa niin, että perillä ollaan N min ennen alkua.
3. Lähettää **hiljaisen puhelinilmoituksen** ja/tai **kuulutuksen** valittuna aikana ennen lähtöä:
   > *Hammaslääkäri klo 14:00* — Lähde 15 min päästä (13:05). Bussi 55 lähtee pysäkiltä Koti 13:23, matka 25 min, perillä 13:50.

Jokainen ilmoitus lähetetään kerran (puhelinilmoitus päivittyy, jos lähtöaika siirtyy).

## Asennus

1. Hae ilmainen Digitransit-avain: <https://digitransit.fi/kehittajille/> ja lisää `secrets.yaml`iin:
   `digitransit_api_key: <avain>`
2. Kopioi `packages/leave_by.yaml` kansioon `<config>/packages/` (configissa `homeassistant: packages: !include_dir_named packages`). Käynnistä HA uudelleen.
3. Kopioi `blueprints/automation/leave_by/leave_by.yaml` kansioon `<config>/blueprints/automation/leave_by/`.
4. Asetukset → Automaatiot → Luo → Käytä blueprintiä → *Leave-by notifications*.

## Säätö (kaikki blueprintin lomakkeessa)

| Kenttä | Mitä |
|---|---|
| Calendars | seurattavat kalenterit |
| Person + "only when home" | läsnäolo |
| Phone notification service | esim. `mobile_app_puhelin`; tyhjä = ei puhelinilmoitusta |
| Announcement action | mikä tahansa toimintolista, käyttää `{{ message }}`: `assist_satellite.announce`, `tts.speak`... |
| Lead times | minuuttia ennen lähtöä, erikseen puhelin ja kuulutus |
| Buffer | perillä N min ennen alkua |
| Look ahead | käsitellään vain N min sisällä alkavat |
| Router | `hsl`, `waltti` tai `finland` |
| Language | `fi` / `en` |
| Ignore locations / skip titles | pilkulla erotetut avainsanat |
| Bike / no bike | avainsanat otsikossa tai sijainnissa sekä tagit (`#bike`, `#transit`) tapahtuman tekstissä |

Kulkutavan järjestys: tapahtuman tagi > avainsanalistat > nopeampi (pyörä vs. joukkoliikenne).

Voit ajaa useita automaatioita (esim. yksi per henkilö); anna jokaiselle oma muisti-`input_text`.

## Testit

`python3 tests/test_blueprint.py` renderöi mallit ilman Home Assistantia.
