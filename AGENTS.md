# AGENTS.md

Retro Win32/Windows XP look-alike Weather Channel desktop client (Tkinter) plus
a weather.com data client and an HTML-structure watchdog.

## Layout

| Path | Purpose |
| --- | --- |
| `weather_desktop.py` | Tkinter UI (weather.com 2008-style chrome, current/PollenCast/Hourly dashboard, OpenStreetMap panel, sidebar sections, Location Manager modal, °C/°F setting) |
| `weather_scraper.py` | Data client (api.weather.com) + `CRITICAL_CHANGE_DETECTED` verifier + report writer |
| `weather_icons.py` | icon-code → GIF category mapping |
| `icons/*.gif` | generated pixel-art sprites (48×48) |
| `tools/make_icons.py` | pure-Python GIF generator (no Pillow) |
| `tools/daily_structure_check.py` | 24-hour scheduled entry point |
| `config/selectors.json` | selector registry + API endpoints/keys |
| `tests/` | pytest suite |

## Commands

```bash
python tools/make_icons.py                      # regenerate icons/*.gif
python weather_desktop.py                       # run the app (needs a display)
python tools/daily_structure_check.py           # structure check (exit 0/1/2)
python weather_scraper.py --all-pages --update-selectors   # auto-repair moved selectors
pytest                                          # offline suite (unit + watchdog)
xvfb-run -a pytest tests/test_gui_smoke.py -m gui
WEATHER_LIVE=1 pytest -m live                   # hits weather.com
python -m ruff check .                          # lint (must be clean)
```

## Key facts

* weather.com is a **Next.js SPA**: weather data is *not* in the static HTML.
  Data comes from `api.weather.com`; the HTML is fetched only to check that
  `data-testid` anchors still exist (a cheap canary for layout drift).
* An API key is discovered from weather.com JS bundles; `config/selectors.json`
  → `api.key_fallback` is the offline fallback. Do not hardcode keys elsewhere.
* Statuses: `OK`, `WARNING_SELECTOR_MISSING`, `CRITICAL_CHANGE_DETECTED`.
  Only `strict: true` pages raise CRITICAL. Every monitored page should be
  strict and declare at least one critical selector.
* On CRITICAL, `ChangeReportWriter` writes
  `logs/critical-change-<page>-<ts>.log` (broken vs present selectors, the
  registry in effect, a re-training prompt) and saves the raw HTML under
  `logs/snapshots/` (last 10 kept). `logs/` is gitignored.
* `WeatherChannelClient.sync_structure()` re-points a moved `data-testid` at
  the closest live anchor (name similarity ≥ `SELECTOR_MATCH_THRESHOLD`) and
  rewrites the registry (`selectors.json.bak` kept). The UI runs it at startup
  and from the sidebar's **Update Weather** item (below Settings); the CLI
  exposes it as `--update-selectors` / `daily_structure_check.py --auto-repair`.
  Unmatched layouts still raise CRITICAL and are never rewritten.
* `paths.sync_user_config()` seeds the writable registry and upgrades it when
  the bundled `version` is newer. Known pages are replaced, user-only pages are
  kept, and `selectors.json.bak` is written; a same/newer user version is never
  clobbered. This migrates old `%APPDATA%` registries (e.g. the retired
  `DynamicMap` anchor) after an app update. Call it before constructing a
  client in every entry point.
* The UI must stay standard-library Tkinter; only the data layer uses
  `requests`/`beautifulsoup4`.
* The home view is the **Healthy Living** dashboard: current conditions,
  PollenCast, Hourly tabs (36 Hour / 2 Day / Weekend), a location-centred
  OpenStreetMap panel and Weather Details. The sidebar mirrors the weather.com
  sections; **Settings** and **Update Weather** are Quick Links (Update Weather
  immediately below Settings). Icons are generated at 48×48 with transparency
  index 0 and outlined clouds so they read on white panels.
* The map is centred on the **primary** location. `EuropeMap` fetches
  OpenStreetMap tiles through `WeatherChannelClient.get_map_tile` in a
  background thread and falls back to a drawn regional map when offline. The
  configured primary location also drives the current conditions, hourly tabs
  and 7-day forecast.

## Testing conventions

* `tests/conftest.py` provides `FakeSession`/`FakeResponse` and payload builders.
  No test may hit the network except those marked `live`.
* `tests/test_structure_watchdog.py` is the authoritative coverage for selector
  drift: renamed selector, removed selector, full layout rewrite.
* `tests/fixtures/weather_today_ok.html` mirrors the real page's anchors; keep
  it in sync with `config/selectors.json`.
* Markers `live` and `gui` are excluded by default via `pytest.ini`.
* `tests/test_packaging.py` reloads `paths` with `sys.frozen`/`sys._MEIPASS`
  faked to assert the frozen layout. Reload in a `finally` so other tests see
  the source layout.

## Packaging

* `paths.py` is the single source of truth for filesystem layout.
  `RESOURCE_DIR`/`ICON_DIR` are read-only and come from `sys._MEIPASS` when
  frozen; `DATA_DIR` (settings, logs, snapshots) is `%APPDATA%\WeatherChannelDesktop`.
  Never reintroduce `Path(__file__).parent` for these.
* `packaging/weather_desktop.spec` embeds `icons/` and `config/selectors.json`
  and excludes `PIL`/`pytest` from the bundle. `.gitignore` has `*.spec` but
  whitelists this one; keep that exception.
* `assets/weather.ico` is generated by `tools/make_icon_ico.py` (Pillow is
  build-time only; the app itself never imports it).
* The frozen `.exe` supports `--selftest [--no-window]`, which the CI build job
  runs to prove the bundle resolves its resources. Extend it when adding
  bundled files.
* CI (`.github/workflows/build.yml`) builds the x64 **and** x86 executables on
  `windows-latest`; the x86 one comes from `setup-python` with
  `architecture: x86`. It publishes both plus `SHA256SUMS.txt` to the `latest`
  release. Windows-only PyInstaller options (icon, version info) are ignored
  when building on Linux, which is fine for validating the spec locally.
