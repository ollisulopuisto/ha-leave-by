# ha-leave-by

Home Assistant -integraatio: **"lähde viimeistään" -ilmoitukset kalenteritapahtumille, joilla on sijainti.**
Joukkoliikenne (HSL / Waltti / koko Suomi, Digitransit) ja pyörä oikean aikataulun mukaan.

*In English: [README.md](README.md)*

Joka 5. minuutti:

1. Etsii valituista kalentereista tapahtumat, joilla on sijainti (ei koko päivän tapahtumia, ei etäkokouksia, ei sulkemiasi).
2. Kysyy Digitransitilta joukkoliikenne- ja pyöräreitin kohteesta `zone.home` niin, että perillä ollaan N min ennen alkua.
3. Lähettää **hiljaisen puhelinilmoituksen** ja/tai **kuulutuksen** valittuna aikana ennen lähtöä:
   > *Hammaslääkäri klo 14:00* — Lähde 15 min päästä (13:05). Bussi 55 lähtee pysäkiltä Koti 13:23, matka 25 min, perillä 13:50.

Jokainen ilmoitus lähetetään kerran (puhelinilmoitus päivittyy, jos lähtöaika siirtyy). Jos lähetys epäonnistuu, sitä yritetään uudelleen seuraavalla tarkistuksella, kuulutusta enintään kolme kertaa. Jos reittihaku epäonnistuu (osoitetta ei löydy, reittiä ei löydy tai Digitransit-virhe), lähetetään kertaluonteinen hiljainen virheilmoitus.

## Asennus HACS:lla / Marketplacessa

1. Hae ilmainen Digitransit-avain: <https://digitransit.fi/kehittajille/>.
2. Avaa Home Assistantissa **HACS** (tai **Marketplace**), lisää `https://github.com/ollisulopuisto/ha-leave-by` mukautettuna **Integration**-repona (kunnes se on oletuslistalla) ja asenna **Leave-by**.
3. Käynnistä Home Assistant uudelleen.
4. Mene **Asetukset → Laitteet ja palvelut → Lisää integraatio → Leave-by**.
5. Syötä Digitransit API-avain, valitse reititin (`hsl`, `waltti` tai `finland`), kieli (`fi` / `en`) ja kalenterit sekä säädä ilmoitukset.

Voit lisätä useita instansseja (esim. yksi per henkilö). Jokaisella on oma pysyvä muisti automaattisesti.

## Asetukset

Avaa **Asetukset → Laitteet ja palvelut → Leave-by → Määritä**:

| Valikon kohta | Mitä |
|---|---|
| Kalenterit, reititin ja läsnäolo | Digitransit-reititin, kieli, kalenterit, henkilö ja "vain kotona" |
| Ilmoitukset ja ajoitus | Puhelimen `notify`-palvelu (tyhjä = pois), kuulutustoiminto (`message` ja `title`), ennakkoajat, saapumispuskuri, aikaikkuna |
| Avainsanat ja tagit | Ohitettavat sijainnit, otsikkosuodatus, tarkka otsikko-ohitus (jakaa `/`-merkillä), aina/ei-pyörällä-avainsanat, `#bike` / `#transit` -tagit |
| Apu-entiteettien ohitukset | Valinnaiset `input_number` / `number` / `input_text` -entiteetit hallintapaneelista muokkaamiseen |
| Päivitä Digitransit API-avain | Vaihda ja tarkista API-avain |

Kulkutavan järjestys: tapahtuman tagi > avainsanalistat > nopeampi (pyörä vs. joukkoliikenne).

## Toiminnot

Näitä voi kutsua **Kehittäjätyökalut → Toiminnot** -näkymästä, automaatioista tai skripteistä:

- **`leave_by.travel_time`** (palauttaa vastauksen): laskee joukkoliikenne- ja pyöräreitit kotoa (`zone.home`) annetulle `address`- ja `arrival`-arvolle (valinnaiset `prefer`: `auto` | `bike` | `transit`, `router`, `entry_id`). Palauttaa kentät `transit_min`, `bike_min`, `best`, `travel_min`, `leave_at`, `leave_at_iso`, `arrive_at`, linja- ja pysäkkitiedot (tai `error`).
- **`leave_by.test_notification`**: lähettää esimerkkipuhelinilmoituksen ja/tai -kuulutuksen nykyisillä asetuksilla muuttamatta ilmoitusmuistia (valinnainen `channel`: `all` | `phone` | `speech`, `entry_id`). Palauttaa haluttaessa lähetystilan ja muodostetut viestit.
- **`leave_by.check_now`**: ajaa kalenteritarkistuksen heti (valinnainen `dry_run`: oletuksena `true`, `entry_id`). Kuiva-ajona raportoi, mitä lähetettäisiin (myös ohitussyyt, reittitulokset ja viestien esikatselun) lähettämättä ilmoituksia tai muuttamatta muistia.

## Vanha manuaalinen asennus (package + blueprint)

Alkuperäinen YAML-paketti ([packages/leave_by.yaml](packages/leave_by.yaml)) ja blueprint ([blueprints/automation/leave_by/leave_by.yaml](blueprints/automation/leave_by/leave_by.yaml)) säilytetään repossa käsin asennettavana vaihtoehtona:

1. Lisää `digitransit_api_key: <avain>` tiedostoon `secrets.yaml`.
2. Kopioi `packages/leave_by.yaml` kansioon `<config>/packages/` (vaatii `homeassistant: packages: !include_dir_named packages`) ja käynnistä HA uudelleen.
3. Kopioi `blueprints/automation/leave_by/leave_by.yaml` kansioon `<config>/blueprints/automation/leave_by/`.
4. Asetukset → Automaatiot → Luo → Käytä blueprintiä → *Leave-by notifications*.

## Kehitys ja testit

```bash
uv sync --dev
uv run ruff format --check .
uv run ruff check .
uv run pytest
uv run python tests/test_blueprint.py
```

## Tilanne

Mitä on tehty, tunnetut bugit ja mitä on jäljellä: [ROADMAP.md](ROADMAP.md) (englanniksi). Julkaistut muutokset: [CHANGELOG.md](CHANGELOG.md).

## Huomioita

- Kotisijainti = `zone.home`.
- Vaatii Home Assistant 2026.3.0+ paikallisia integraation brändikuvakkeita varten.
- Ei ole virallinen HSL- tai Digitransit-tuote.
- Lisenssi: [MIT](LICENSE).
- Ilmoita ongelmista [issue-seurannassa](https://github.com/ollisulopuisto/ha-leave-by/issues).
