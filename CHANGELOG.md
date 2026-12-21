# Changelog

All notable changes to tsconfig are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project uses [Calendar Versioning](https://calver.org/) (`YYYY.M.PATCH`).
A release is a tag `YYYY.M.PATCH` that equals `version` in `pyproject.toml`; CI builds the image
and creates the GitHub release only when it does and this file has a section for it.

## [2027.0.2] - 2026-12-21

### Added

- `GET /api/configs/` also returns `station`: the tsOS release and, with the image manifest, every service's version and commit. A deploy from ecohub reads it to write configs the station can read (trackIT-Systems/ecohub#417).
- `tsconfig-schema`: file specs mark the key paths a station can override (`overridable`), `apply_overrides` puts a station's values in place of the group's, as a whole, and `check_override` checks a value. The first is `soundscapepipe.yml` `detectors.yolobat.species_list`, the station's species list; it needs soundscapepipe 2027.0.2 and yolobat 2027.0.3 and is left out for older stations (trackIT-Systems/ecohub#418).

## [2027.0.1] - 2026-12-17

The first release of the 2027 series: development continues on `main` for tsOS 2027; `release/2026` keeps the version for tsOS 2026 images. The config schemas by service version (#31).

### Added

- `tsconfig-schema` in `schema/`: the schemas of `radiotracking.ini`, `soundscapepipe.yml`, `schedule.yml`, `tslocation.yml`, `lotekfsk.yml`, `authorized_keys`, `userconf.txt` and `hotspot.nmconnection` as a package of its own, text in and text out, without the station environment. ecohub installs it from git (`subdirectory = "schema"`). Keys and files carry the service versions that support them; `for_versions` writes a config for one station's versions, `upgrade` brings an older file to the newest schema, `resolve` gives the service versions of a tsOS release that doesn't report them (tsOS-audio from 2026.5.2, tsOS-vhf from 2026.9.1, tsOS-fsk)
- tstelemetry collector `services`: version and commit of every service of the image, from `/usr/lib/tsos/versions.json`; not started on images without it
- `lotekfsk.yml` is a config type: accepted in config bundles and kept in server-mode config groups, validated as strictly as lotekfskd reads it

### Changed

- The app reads and writes its config files through the package. A file is read in the newest schema: radiotracking's `status_interval` becomes `levels_interval_s`, `schedule`, `mqtt_verbose` and `[dashboard]` are left out, and soundscapepipe model paths are given below their models folder (`yolobat11_2026.3.1/model.xml`). It is written for the service versions of the station (from the image's manifest, or the tsOS release); in server mode nothing is filtered
- Saving the radiotracking and schedule pages keeps the keys the pages don't edit (e.g. `fullscale_dbm`, `shadow_bins`), as the soundscapepipe page already did
- Soundscapepipe: a group's species must be non-empty names, each once

### Fixed

- A config bundle with `userconf.txt` was rejected as an unsupported file
- `[]` in `radiotracking.ini` was read as `['']`

## [2026.12.3] - 2026-12-17

### Fixed

- BLE gateway: an adapter that cannot be powered (blocked by rfkill) no longer gets the gateway restarted by the systemd watchdog every 2 minutes; it waits for the adapter, logs that once and keeps retrying the registration

## [2026.12.2] - 2026-12-15

### Changed

- Server image: based on `python:3.13-slim-trixie` (with `apt-get upgrade`) instead of `python:3.13-trixie`, 365 MB instead of 1.75 GB, without fixable HIGH or CRITICAL findings in the image scan (was 1 CRITICAL, 172 HIGH) (trackIT-Systems/backend#59). Every image carries an SBOM and build provenance, also in zot (trackIT-Systems/backend#57).
- A release tag must equal `version` in `pyproject.toml` and have a section in this file; otherwise CI builds no image. A release tag now also creates the GitHub release with that section as notes. Tags with a suffix (`-rc1`) are not checked.

### Security

Server mode, from a security review (#19); tracker mode is not affected:

- Without OIDC configured (e.g. no `DOMAIN`), server mode refuses every request that needs a login
  (503) instead of letting everyone in, and starts instead of crashing on the missing `DOMAIN`.
- The login uses PKCE with `S256` instead of `plain`.
- The page to return to after the login (`return_to`) must be on this site: a relative path or a URL
  on the host of the OIDC redirect URI. Before, any URL was redirected to (open redirect).
- Tokens are only accepted with asymmetric signatures (RS, PS, ES), not unsigned or HMAC-signed.
- The provider's keys (JWKS) are fetched again after an hour, and on a token with an unknown key id
  (at most once a minute), so logins keep working after a key rotation without a restart.
- Logins that don't come back within 10 minutes are forgotten, and at most 1000 are kept, so
  unauthenticated requests to `/auth/login` can't grow the memory without limit.

The unvalidated `config_group` path from the same review was already fixed: a group is exactly
two plain path segments.

### Added

- tstelemetry: `journal.ignore` in `tstelemetry.yml` drops known noise (by unit and/or identifier,
  and a regular expression on the message) before it is published; `journalstats` counts it in a
  new column `ignored` (#26).
- USB drives under the disk usage on the status page: a drive that is not used for `/data` (and
  why, e.g. FAT32), is being checked, or whose check repaired errors gets one line, read from
  tsOS-base's `tsos-usb-data` (`GET /api/storage/usb`). An unused drive has a "Format as exFAT"
  link, which erases it after a confirmation and creates one exFAT partition
  (`POST /api/storage/usb/<disk>/format`, privileged op `format-usb`, only for USB drives
  `tsos-usb-data` has seen) (tsOS-base#79).

### Fixed

- On a slotted boot partition (tsOS 2027 boot slots), hostname, timezone and regulatory domain changes are written to the active slot's `cmdline.txt` (`slot-<label>/cmdline.txt`), which the firmware reads, instead of the unused top-level one (tsOS-base#68).
- tstelemetry: a journal message that keeps repeating no longer costs two MQTT messages every
  10 minutes forever. When its window ends with repeats, the count is sent and the window stays
  open, twice as long each time up to `repeat_window_max` (24 h): about 8 messages a day instead
  of 288. Before, the next repeat opened a new window and was sent again with `repeated: 0` (#26).

- Saving the soundscapepipe settings no longer deletes the keys the page doesn't edit, such as
  `confidence` (also per group), `pre_s`, `lat`/`lon`, `input_device` or the `mqtt` keys. The file
  was written from the page's keys alone; now the keys the page doesn't model are kept from the
  file, per group by name (#24).
- The soundscapepipe validation reported an invalid input length or channel count twice, and
  `length_s` and `soundfile_limit` (also per group) only took whole numbers, while soundscapepipe
  reads floats (#25, in part).

## [2026.12.1] - 2026-12-10

### Security

- Config deployment by ecohub works again in tracker mode. Since the operator login, ecohub's version check (`GET /api/configs/`) and bundle upload (`POST /api/configs.zip`), which carry no credentials, were refused with 401. Requests from the addresses in the new `deploy.hosts` setting of `tsconfig.yml` (default `172.16.0.1`, the WireGuard server; a device config without the section uses the shipped one, `[]` turns it off) may make exactly these two requests without login; everything else, including the bundle download `GET /api/configs.zip`, still needs one. The address is Caddy's `X-Forwarded-For`, which Caddy overwrites, and must be a single value (`is_trusted_deployer` in `app/auth/session.py`). Uploads are logged at INFO with the address
- Logs no longer contain the OIDC session ID (front-channel logout), nor the user name of a failed login unless it is `pi` or `root`: a password typed into the user name field would otherwise have reached the journal and, through tstelemetry's journal topics, MQTT
- Operator authentication in tracker mode. The web UI, API and web shell now require a login with the `pi` account's password, checked through PAM (`app/auth/pam_auth.py`, service `/etc/pam.d/tsconfig`). Sessions are an HttpOnly cookie with an 8-hour sliding expiry, signed with a key held only in memory (a restart logs everyone out). Failed logins back off per client and device-wide (no hard lockout). Server mode (OIDC) is unchanged
- Requests made directly by a process on the device (loopback, without the forwarding headers the reverse proxy adds) need no login, so `tsconfig-ble` keeps working by calling `127.0.0.1:8000` directly; anything arriving through Caddy is authenticated
- Staff login: `root` with root's password is accepted on the web login form, on WebDAV (HTTP Basic) and by the BLE Authenticate characteristic (optional `"username"`, default `"pi"`), in addition to `pi`. Root's password is verified with `su -c true root` under a pty, since `pi` cannot verify another account through PAM; a locked root (no `TSOS_ROOT_PASSWORD`) simply fails, so the feature needs no setting. Root gets stricter, independent login throttling, at most two concurrent `su` checks, and control characters in its password are refused. Logging in as root grants no extra rights
- New `GET /auth/check` for the reverse proxy's `forward_auth`, used to protect Filebrowser (`/data`). For WebDAV (`/data/dav/`) it also accepts `Authorization: Basic` with the `pi` password, verified through PAM with the same backoff and a 60-second in-memory cache of verified credentials; Basic is accepted nowhere else
- BLE gateway: gated characteristics (writes, logs, the systemd service list) require an encrypted link (BlueZ Just Works pairing agent, `encrypt-*` GATT flags) and a per-connection login with `pi`'s password through the new Authenticate characteristic `00001005-...`; the old `check_pairing` stub is gone. `--no-pairing` is now an alias of `--no-auth`. The login ends on disconnect
- New `hotspot.nmconnection` bundle member for the access-point profile. A bundle's `[connection]` section and `ssid` are ignored (the on-disk ones win), the profile is written root-only (0600), loaded into NetworkManager, and rolled back if NetworkManager rejects it. The profile is never served through the API and cannot be deleted through `delete-config`. New privileged op `stat-config` (existence and mtime only) lets the "bundle is newer" check work for it despite the root-only directory
- Failed config saves no longer send the Python traceback to the client (it is still logged)
- A login over HTTPS (`X-Forwarded-Proto: https` from the reverse proxy) gets the `Secure` session cookie `__Host-tsconfig_session`, which browsers never send over plain HTTP; logins over HTTP keep `tsconfig_session`. Either cookie is accepted, and logout clears both
- Mountpoints on the status page are rendered as text, not HTML: a mount path containing markup was inserted unescaped. Their Filebrowser links encode the path
- Tracker mode refuses state-changing requests (POST, PUT, PATCH, DELETE) and web shell connections whose `Origin` names another site (403), in addition to the `SameSite=Lax` session cookie. Requests without `Origin` (curl, the BLE gateway) are not affected; the same device over HTTP and HTTPS counts as one origin
- The mqttutil configuration (`mqttutil.conf`, the Reporting tab, `/api/mqttutil`) is gone. Its tasks were Python expressions that mqttutil evaluated, so editing them meant running code as `pi`. Its successor `tstelemetry` is configured only by root-owned build-time data, which tsconfig does not edit

### Added

- `soundscapepipe.yml` model paths are rewritten to the station's installed models when the config is saved (upload, bundle, web UI): paths of older tsOS-audio images (`/home/pi/pybirdedge/birdedge/models/...`, `/home/pi/yolobat/models/...`), which ecohub keeps writing for stations that still run them, become their `/opt/<package>/models/...` equivalents, and a config may name only the model (`MarBird_EFL0_GER.onnx`) or its folder (`yolobat11_2026.3.1`). The match is by trailing path components and must be unambiguous; a path naming a model that is not installed is left as is. The rewrites are reported as `model_paths_resolved` in the save result, and the uploaded file's mtime is kept. Without installed models (server mode) nothing changes (`app/configs/model_paths.py`)
- Live page: a **Lightbarrier** tab for tsOS-audio stations with a light barrier (`lightbarrier.yml` and `lightbarrier.service` present; `lightbarrier` in `/api/available-services`). It reads in the browser, like the other tabs, lightbarrierd's JSON topics: Passages (the duration of each passage, coloured by direction; triggers, outer-to-inner time and block time in the tooltip) and Barriers (the difference, active or ambient voltage of each barrier pair, or how long a measurement took, every 60 s), and envsensed's: Environment (temperature, humidity or another value of each envsense sensor)
- Live page: a **Lotek FSK** tab for tsOS-fsk stations (`lotekfsk.yml` and `lotekfskd.service` present; `lotekfsk` in `/api/available-services`). It reads lotekfskd's JSON topics in the browser like the other tabs: Signal Strength (RSSI per receiver, of the matched transmissions or of every detection), Tags (a row per tag over time, and a table of the tags in the window with their strongest RSSI per receiver and bad CRCs) and Receivers (the latest state of each receiver and of the daemon)
- Telemetry daemon `tstelemetry` (`app/telemetry`, script `tstelemetry`), the successor of mqttutil. It runs as its own service and publishes the station's health through explicit collector modules: `system`, `timesync`, `thermal`, `disk`, `pmic`, `throttled`, `clocks`, `voltages`, `wittypi`, `network`, `modem`, `configs`, `release`. Every reading goes out over MQTT as `<host>/tsconfig/<collector>/{csv,json,cbor}` with the collector's columns, without a time: QoS 0, not retained, so a reading that arrives is current, and the receiver stamps it on arrival (tsOS-base docs/time.md). There is no state topic and no last will. Readings are appended to `/data/<host>/tsconfig/<collector>/<host>_<YYYY-MM-DD>_<collector>.csv` with `time` (UTC offset) first, only once the clock is trusted (chrony has a source: NTP, GNSS or the RTC checked by tsscheduled); readings before that only go over MQTT. `timesync` reports chrony's source (`none`, `rtc`, `ntp`, `gnss`), stratum, error bound (`error_s`) and the station's clock as a value (`station_time`). Intervals are aligned to the clock. A collector whose hardware is missing is skipped at startup; one that fails logs once, not every interval. `tstelemetry --once -v` prints one round
- `tstelemetry` publishes journal entries from `info` up as `<host>/tsconfig/journal/<unit>/<level>/{csv,json,cbor}` (MQTT only), with the columns `time`, `synced`, `identifier`, `message`, `repeated`. `<unit>` is the unit without `.service` (systemd's messages about a unit count as that unit's, kernel messages as `kernel`), `<level>` the syslog name (`err`, `warning`, ...). The MQTT bridge selects which units and levels leave the station. Limits counted per level, all configurable in `tstelemetry.yml` (`journal:`), keep the volume bounded: a repeated message is sent once per 10 minutes and then with its count, at most 10 entries per unit at once and then one a minute, at most 100 per hour per level, messages cut to 256 characters (a traceback keeps its first and last line). It follows `journalctl` and keeps its cursor in `/var/lib/tstelemetry`, so a restart continues where it stopped
- Location daemon `tslocationd` (`app/location`, script `tslocationd`, tsOS-base `tslocation.service`), as designed in tsOS-base's docs/location.md. It keeps the configured reference (`/boot/firmware/geolocation`), the measured position and the effective one apart, and never writes the reference. GNSS runs on the LTE modem, switched through ModemManager's `gps-unmanaged` location source (`mmcli`); fixes come from gpsd's JSON protocol (no new dependency). Modes from `/boot/firmware/tslocation.yml`: `stationary` averages a fine fix over `fix_duration` when there is none, it is older than `fix_max_age` (or `recheck_interval` while deviating) or the serving cell (ModemManager's `3gpp` source) has not been seen at the position before; the state is `confirmed` within `threshold` of the reference, `deviating` beyond it, and `proposed` once `settle_count` fixes agree within their accuracy, their average being the proposed reference. `mobile` keeps GNSS on and records a track point every `track_interval` (default 1 s, counted in GNSS time: the receiver's once-a-second report is the clock) or `track_distance`, to the `track` file and topic. gpsd's several reports per GNSS second count as one fix, also for the fine fix's average. `off` reports nothing. In every mode a fine fix is made when chrony has had no time source for `time_max_age` (`chronyc -c tracking`). The state, the known cells and the latest fixes are kept in `/var/lib/tslocation/state.json`. Outputs: `/run/tslocation/location.json` and `/run/tslocation/geolocation` (geoclue format, the effective position), MQTT `<host>/tslocation/{fix,track,state,cell}/{csv,json,cbor}` (QoS 0, nothing retained; `state` sent when it changes; `fix` and `track` lead with their GNSS `time`, `cell` and `state` carry none) and daily CSV files `/data/<host>/tslocation/{fix,track,cell}/`, with the telemetry conventions (fixes and track points are written at once, as their GNSS time is trusted). The chrony query moved to `app/utils/chrony.py`, shared with the `timesync` collector. Durations in the settings are seconds or strings such as `7d` (`pytimeparse`, new in the `tracker` extra)
- `GET /api/location` returns `/run/tslocation/location.json`, or null without the location daemon. The status page's Location card draws the latest fix (with its accuracy) next to the configured position, and shows the mode, state, deviation and a proposed position; it also shows the map when there is a fix but no configured position
- `POST /api/location/fix` and **Measure with GPS** on the status page (stationary mode): the location daemon makes a fine fix at once. tsconfig asks over the daemon's control socket; `location.json` has `fixing` true while it runs, and the card says that GPS is switched on. Below the map, three compact columns like Time & Date: **Configured** (position, mode with a link to its settings), **GPS Measurement** (position and accuracy, age and satellites) and **Assessment** (the state in plain words, e.g. "Moved: new position proposed", explained in its tooltip; the distance; a proposed position), with the map's symbols as legend. The configured position's marker opens a popup like the GPS measurement's (position, accuracy, altitude, distance). The map refreshes the fix every 10 s without moving the view: it opens zoomed to show every position, and **Show all positions** (a map button) zooms there again, including your own position once shown. Yellow dashed lines join the configured position, the fix and your position, with the distance on tap; your own position opens a popup like the others, and its accuracy circle no longer covers the markers beneath it
- **System Settings > Location** edits `tslocation.yml`, on a station and in server-mode config groups (`tslocation.yml` is one of the versioned group files): the mode as a normal setting, every other key in expert mode, grouped into Receiver and Fine Fix, Stationary Checks, Mobile Tracking and Clock (groups the selected mode does not use are dimmed), with the tslocation service box (status, start/stop, restart, logs) on a station. Empty fields are left out of the file, so the daemon's default applies; the defaults are shown as placeholders from the new `GET /api/tslocation/defaults`. `GET`/`PUT /api/tslocation` and `POST /api/tslocation/validate` as for tsupdate. `pytimeparse` moved from the `tracker` extra to the core dependencies, as the server validates durations too. `tslocation` is in the default services list (expert)
- Control socket of the location daemon, `/run/tslocation/tslocation.sock` (`app/location/server.py`), with the protocol of solarlifed and smartsolard (one JSON object per line): `status`, `fix` (waits for the fine fix and answers with it, or `--no-wait`), `cells`, `config` and `watch` (streams every change of `location.json`). The new command `tslocation` (`app/location/cli.py`) is its client and adds `mode`, which writes `tslocation.yml` through the privileged write path and restarts the daemon
- `tslocation.yml` is a config type (bundles, upload, download), validated with the daemon's settings model; saving it restarts `tslocation`
- Collector `journalstats` (every 600 s): entries and dropped entries per unit and level of the journal source
- `configs/tstelemetry.yml`, installed by the image as `/etc/tsconfig/tstelemetry.yml` (like `tsconfig.yml`): collectors on/off, intervals, MQTT formats, file output. It is not operator configuration: not on the boot partition, not in config bundles, no page. An invalid file is ignored by the daemon. Bundles that still contain `mqttutil.conf` are accepted, and that file is skipped
- Live dashboard (new **Live** tab, tracker mode with radiotracking or soundscapepipe): the browser reads the station's own MQTT broker over WebSockets at `/mqtt` (tsOS-base serves it behind the login) and draws what arrives; tsconfig itself subscribes to nothing and stores nothing. The page has a tab for each service that is available (like the System Settings page, and in the URL: `#live/radiotracking`, `#live/soundscapepipe`), and a **Time window** selector (30 seconds, 1, 2 or 5 minutes) that shows less than the 5 minutes that are kept, on every chart; the counts and axes follow at once. The Radiotracking tab has three panels: **Signal Power** (matched signals, one dot per SDR and signal; a switch chooses `matched` in dBW, uncalibrated, or `calibrated` in dBm at the antenna port, where SDRs without a calibration are not drawn), **Frequency Usage** (the frequency of the matched signals over time) and **Signal Detail** (the raw signals of every SDR, with a choice of the value on the vertical axis: max, avg, snr, noise, std, frequency, duration, or any other number the station adds). The vertical axes follow the radiotracking configuration, read from `/api/radiotracking`: matched power goes from `signal_threshold_dbw` to a static -30 dBW (calibrated power in dBm is fitted to the data), frequency from the centre frequency minus half the sample rate to plus half, in Signal Detail max and avg have the power axis, frequency the frequency axis, duration `signal_min_duration_ms` to `signal_max_duration_ms`, and the other dB values (std, noise, snr) are fitted to the data but never span less than 10 dB. The limits are widened by 3% so a dot on a limit is not cut in half, and without a configuration every axis is fitted to the data. The SDRs have the colours of the compass on every plot: 0 blue (north), 1 yellow (east), 2 red (south), 3 green (west). On every plot a dot's diameter shows the signal's duration: 6 px at 20 ms, proportional to it, between 3 and 24 px. Signals are drawn at the message's own `Time`, on a 24-hour time axis without a date that follows the browser's clock and slides continuously, so a station clock that is off, or detections that arrive late, show as signals away from "now": the card says by how much the latest signal arrived after its `Time`, warns beyond 5 seconds, and counts signals that are not drawn because their `Time` is more than 5 minutes behind or 10 minutes ahead of the browser. One connection serves all panels; what it reads is kept in the browser for the last 5 minutes, so it survives a switch between matched and calibrated (Signal Power reads both while it is shown) and Stop. Leaving the page or the tab clears it (the time axis keeps moving, so signals held across a visit would come back with a gap). The raw signals of Signal Detail are many more, so they are only read after pressing Start (it stays started while the page is open); everything else is read as soon as the tab opens. The station prefix of the topics is a wildcard, because it is the host name or radiotracking's `station` setting. mqtt.js 5.16.1 and uPlot 1.6.32 are vendored under `app/static/vendor` and loaded when the tab is first opened. A socket that is open stays connected after logout (the login is only checked when it opens). The Soundscapepipe tab has two panels, from soundscapepipe's JSON topics (`<station>/soundscapepipe/{detection,state}/json`, soundscapepipe 2026.10.1 or later): **Detections** (the confidence of every detection, a dot per detection in the colour of its species, with the species' scientific names in the legend, yolobat's codes such as `Nnoc` resolved through `/api/soundscapepipe/species`; a button per detector of soundscapepipe.yml, read from `/api/soundscapepipe`, shows or hides its detections, and a detector that is not configured gets one when it sends; the species with its English and German name, the detector, duration, channel and, for bats, frequencies in the tooltip; from soundscapepipe's inference reports (`<station>/soundscapepipe/performance/json`) each detector has a colour: its button, filled while its detections are shown, shows how far it is behind real time, and a translucent box in its colour shades the block of audio it is analysing now (as long as its window, as far back as its delay: birdedge 5 s blocks about 7 s behind, yolobat 1 s blocks about 2.5 s behind), the boxes of several detectors overlapping; a detector that cannot keep up (load of 0.9 or more, or lost audio) has a warning icon on its button, with load, lag and lost audio in its title; detections are drawn at the start of what was analysed, so the clock warning only shows beyond 30 seconds, as birdedge's arrive about 8 seconds late) and **Input Levels** (peak and RMS of every input channel in dBFS, a dot per report every `status_interval`, 60 seconds by default; SNR and the capture device's ALSA state in the tooltip). Their axes are fixed and need no configuration
- Power section on the status page: a card for each charge controller daemon (`solarlifed`, `smartsolard`) that has readings from the last `system.power_recent_s` seconds (`tsconfig.yml`, default 300), with battery, solar panel, load and controller values laid out like System Resources. Which controller a device has is not configured: a daemon without a controller, or without recent data, has no card. For SmartSolar the card uses the best block with recent data: VE.Direct, then GATT, then the advertisements. Its Refresh button has the daemon read the controller now (`read`)
- `POST /api/power/{solarlife|smartsolar}`: forwards one request (`{"cmd", "args"}`) to the daemon's control socket and returns its reply unchanged, or `null` if the daemon can't be reached. Only `status`, `cached` (both from the daemon's memory) and `read` (asks the controller, up to 120 s) are forwarded; other commands, `write` among them, are refused with 400. Tracker mode only
- `solarlife` and `smartsolar` (the SolarLife and Victron SmartSolar daemons) are in the default services list, in expert mode, so they can be inspected and restarted like the other services; they have no configuration page.
- CI workflow `test.yml`: ruff (check and format, pinned to 0.16.10) and the tests, once with the tsOS image's Python 3.13 and library versions (`.github/device-versions.txt`) and once with current releases. The `dev` dependency group has `httpx2`, which Starlette's test client prefers since 1.7 (it warned when falling back to `httpx`)
- Frontend tests with Node's test runner (`node --test 'tests/js/*.test.mjs'`, a `frontend` CI job): the shared component code against a fake browser, what each settings page sends, and that every component builds
- BLE login with pi's password hash: `{"hash": "$6$..."}` on the Authenticate characteristic logs in as `pi` if it equals pi's entry in `/etc/shadow`, i.e. with the `userconf.txt` line of the config bundle applied to the device, as long as the password has not been changed since. Only for `pi`; throttled together with the password login. `test_ble_client.py` takes `--userconf FILE` / `--hash HASH`. The gateway reads shadow, so it must run as a user in the `shadow` group (`tsconfig-ble` in tsOS-base)
- BLE protocol reference: a section on device identity (use the serial) and on reflashing (tsOS-base gives each install its own Bluetooth address) with how to recognise and handle a stale bond
- BLE protocol reference for client developers (`docs/ble-protocol.md`) and the design of a possible protocol v2 (`docs/ble-protocol-v2-design.md`, proposal only). The README's BLE usage and protocol sections, which described an old format, now link to them
- `GET /api/systemd/logs/{service}` takes `follow=false` (a bounded plain-text answer, no stream) and `lines` (1 to 5000, default 200)
- BLE config upload takes optional `mtime`, `force` and `encoding` (`base64` or `utf-8`)
- Verification of file modification times (`mtime`) and filesystem synchronization (`sync`) on configuration updates

### Changed

- Login page: the form shows the station's host name, has a button to show the password and a spinner while it is checked (the button is disabled, so the form is not sent twice). The navbar no longer shows Radio Tracking and Soundscapepipe: which services the station runs is only known after login
- Under systemd, tsconfig and its daemons log through `python3-systemd`'s `JournalHandler` (Debian package `python3-systemd`, new extra `journal`) instead of an own implementation of the native protocol. The fields are the same, plus `LOGGER`, `THREAD_NAME`, `PROCESS_NAME`, `CODE_ARGS` and, with a traceback, `EXCEPTION_TEXT`; messages over 32 KiB are no longer cut. Without `python3-systemd` (macOS, the Docker image) they log to stderr (tsOS-base#44)
- Status page: the OS Release card shows only the OS name and the support and bug report links (the website is in the footer; Distribution, Tryboot and Active Partition are gone, the latter two stay in `/api/system-info`). The Refresh button keeps its label while refreshing, so the header no longer re-wraps on phones
- Tracker-mode sessions survive a restart: the signing key is kept in systemd's runtime directory (`$RUNTIME_DIRECTORY/session.key`, 0600, tmpfs) and read again at start. A reboot still logs everyone out; without a runtime directory the key stays in memory as before
- tstelemetry's `CsvFiles` takes the directory name (`app`, default `tsconfig`), and drops rows without a trusted time instead of spooling them: no `.spool`, no re-timing, no `_unsynced_` files. A sample with its own trusted time (a GNSS fix) is written at once
- Logging follows tsOS-base's convention (`docs/logging.md`). Under systemd (`JOURNAL_STREAM` matches stderr), tsconfig, `tsconfig-ble` and `tstelemetry` write to the journal over its native protocol, without a new dependency: each entry has the record's syslog priority (`ERROR` → `err`, `WARNING` → `warning`, ...), `SYSLOG_IDENTIFIER` `tsconfig`, `tsconfig-ble` or `tstelemetry` (was `python3`/`env`), and the source location in `CODE_FILE`, `CODE_LINE`, `CODE_FUNC`. The message is `<logger>: <message>`, and a traceback stays one entry. `journalctl -p warning` now works; before, every line was stored as info. uvicorn's own loggers go through the same handler. On a terminal, logs go to stderr as `<LEVEL> <logger>: <message>`
- Log messages follow the rest of tsOS-base's convention, so a working station logs nothing at `WARNING` and a few `INFO` lines at startup. A failure that repeats on every poll or retry is logged once when it starts, again only when its error changes, and once when it works again (`... works again`), with the repeats at `DEBUG` (`app/utils/failures.py`, the pattern of tstelemetry): the status page's readouts (system status, `tsupdate status`, `timedatectl`, `nmcli networking connectivity`, `systemctl show` per service, the modem), the check which services are installed, BlueZ registration retries in `tsconfig-ble`, its requests while tsconfig is down (one `tsconfig API failed` for all of them) or answers with an error, its failing BLE reads, and refused MQTT connections in `tstelemetry`. Before, a failing modem readout logged a traceback at every refresh, and the other readouts failed silently. Tracebacks are only logged at `ERROR` and above; below, the error's text, with the traceback at `DEBUG`. `tsconfig-ble` starts with one `INFO` line (API URL, login required, discoverable) instead of a banner of seven, and logs its setup steps at `DEBUG`. Messages are passed as arguments instead of f-strings, and are one sentence without a trailing `.` or `...`. The OIDC front-channel logout no longer logs the session ID. `tstelemetry`'s daemon logs as `app.telemetry.daemon` instead of `tstelemetry`
- The ModemManager readout behind `GET /api/network/modem` moved to `app/system/modem.py`, shared with the telemetry daemon; the endpoint answers as before
- Dependencies are split by mode: the core is what the web service needs in both modes; the new `tracker` extra has psutil, websockets (web shell), cbor2 and paho-mqtt (telemetry daemon), `server` stays the OIDC login, `ble` the BLE gateway. In server mode the web service no longer imports the tracker-only routers (systemd, system reset, shell, network, power) or psutil, so the server image (`.[server]`) installs none of them. `python-dateutil`, which nothing imported, is dropped. A test imports the web service in each mode with the other modes' extras missing
- The "VHF Signals (External)" link in the navbar to `/radiotracking/` is gone: radiotracking's own dashboard has been removed. The new Live tab takes its place
- The code follows ruff 0.16's default rules (`ruff check` and `ruff format` are clean). Broad `except Exception` handlers now either catch the specific exceptions or log the traceback; failures that used to be logged as a one-line message now show where they happened
- Local times in API responses carry their UTC offset: `current_datetime` of `/api/system-status` and the `timestamp` fields of `/api/timedatectl-status`, `/api/network-connectivity` and config uploads (e.g. `2026-10-16T13:36:25+02:00`). The status page now shows the device time correctly in a browser in another time zone. Service uptimes are computed in UTC, so they stay correct across DST changes
- Shared BLE test fixtures live in `tests/conftest.py` and `tests/ble_helpers.py`
- On a tracker the main `tsconfig.yml` is read from `/etc/tsconfig/tsconfig.yml` (set by `TSCONFIG_CONFIG_FILE`) instead of `/boot/firmware/`; `file_locations.config_dir` inside it is unchanged.
- The default `configs/mqttutil.conf` no longer has a `[solarlife]` task: SolarLife controllers are read by the `solarlifed` daemon (tsOS-base `solarlife.service`), and `solarlife.client.read_device()` no longer exists
- `test_ble_client.py` no longer overwrites the device's config files by default: the config upload is sent with an old `mtime` and expects the refusal, the zip upload and real uploads need `--write-destructive`; the service action test restarts `mqttutil` instead of `chrony`
- Configs of services that are not installed on the device are refused: an upload (zip bundle, single file, `tsconfig zip`) containing e.g. `soundscapepipe.yml` on a device without `soundscapepipe.service` is rejected as a whole with 400 and nothing is written. A service-bound config (radiotracking, soundscapepipe, schedule, tsupdate, mqttutil, mosquitto, wireguard) needs its systemd unit; base-system configs (authorized_keys, cmdline.txt, ...) are always accepted. A system reset skips such files instead of failing. `/api/available-services` and the config listing and bundle download leave them out, so a stale file no longer shows a tab and a downloaded bundle uploads again ([#16](https://github.com/trackIT-Systems/tsconfig/issues/16))
- Settings pages follow the same rule: saving the config of a service that is not installed is refused (400), and the page no longer includes the tab markup for it
- The authentication middleware and the proxy-headers middleware are pure ASGI middleware instead of `BaseHTTPMiddleware`. The login check now also covers websocket handshakes (the web shell keeps its own check as well): an unauthenticated or cross-origin handshake is refused before it is accepted. The application's responses, including the log stream and its disconnect detection, no longer pass through a per-request task. The unused `request.state.base_url` middleware is gone
- Dependency declarations match what the code imports: `starlette`, `pydantic` and `anyio` are declared (they are imported directly), the OIDC libraries are the `server` extra and the BLE gateway's are the `ble` extra (instead of dependency groups; `pip install "tsconfig[server]"`, `pdm install -G server`), and the test tools are the `dev` group. `tests/test_dependencies.py` fails if an imported module is not declared. The Dockerfile installs `.[server]`, `pdm.lock` is regenerated, and the README's install steps are current (Python 3.12, no reference to a script that no longer exists)
- Web UI: the settings pages share their common behaviour (`mixins/configPageMixin.js`, built from `lifecycleMixin`, `toastMixin`, `serverModeMixin` and `serviceLogsMixin`): the status box of the service, Save, Save & Restart, Deploy, toasts and the log buttons. About 1,350 lines of per-page copies are replaced by about 400 lines of shared code; server mode is read from `serverModeManager` instead of `window.serverModeManager` (still exposed for the navbar), and the unused `window` globals are gone. How it fits together and how to add a page: `docs/frontend.md`
- Web UI: the status page is split into components. `statusPage` keeps the system state and its refresh; the services card (`servicesList`), the radiotracking and soundscapepipe cards, the location map and the live audio player are components of their own, and the audio player's code, which was pasted into two templates, exists once (`docs/frontend.md`). The cards follow the refresh through `serviceManager` and a `status-refreshed` event; the status page's request pattern is unchanged
- The application's own static files (JS, CSS) are sent with `Cache-Control: no-cache`, so a browser asks before reusing its copy and does not run old scripts against an updated API. Unchanged files answer 304; the vendored libraries stay cacheable
- The Mapbox token for the status page map is read from `tsconfig.yml` (`map.mapbox_token`) instead of being hard-coded in `statusPage.js`. A `tsconfig.yml` without a `map` section (a device's copy from an older image) uses the token shipped with the code; an empty token shows the OpenStreetMap street map instead of Mapbox satellite imagery
- The web shell now starts in the home directory of the user the service runs as (was the tsconfig source directory)
- BLE error responses for missing authorization are now `{"error": "Authentication required", "code": 401}` (was `Pairing required` / 403)
- Consistent log-level policy (documented in README): INFO is limited to one-off events. HTTP access logs and httpx/httpcore client logs are now DEBUG-only (override with `ACCESS_LOG_LEVEL`); per-request token/auth INFO messages and BLE write messages moved to DEBUG; stray `print()` calls in the network and soundscapepipe routers now use the logger
- Server mode: config groups are project-scoped and read from `{project}/{group}/` under the config root. The UI is opened with `?project=<pid>&config_group=<id>` and lists only that project's groups; without `project` it lists all groups by project. Deploys go to ecohub's `POST /api/projects/<pid>/config-groups/<id>/deploy` (#22)
- Restrict 'maintenance' schedule entries to fixed clock times (HH:MM) and disable astronomical relative references
- Allow selecting and retaining 'No output device' (disabled) in the Soundscapepipe UI even when no output hardware is detected or list of devices is empty. The Expert Mode field is left blank when disabled, resolving to 'none' in memory and completely omitted from `soundscapepipe.yml` on disk (Issue #5)
- The operator account name and home directory (`pi`, `/home/pi`) are defined once in `app/identity.py` instead of being repeated across the code; no behaviour change.
- Server SSH keys on the SSH keys page come from `/boot/firmware/authorized_keys`, which sshd now reads in place for `pi` (tsOS-base), instead of the `~/.ssh/authorized_keys2` copy. Keys from a bundle upload show up immediately

### Fixed

- Server mode: a config group link (ecohub's "Configure", `?project=<p>&config_group=<g>`) opened the project's first group when the user had to log in first. The login redirect put the page URL into `return_to` unencoded, so `config_group` became a parameter of `/auth/login` and was dropped. The page URL is now percent-encoded (#30)
- Full-screen programs in the web shell (e.g. `tsflash tui`) wrapped every line until the browser window was resized: the shell told the device a terminal one column wider than it showed. It now sends the size the terminal was fitted to
- Radiotracking settings could not be saved: the page still had the Dashboard section (host, port, max signals), and its `required` fields were empty for a `radiotracking.ini` without `[dashboard]`. The browser blocked the submit silently, because the fields are hidden outside expert mode. The dashboard is gone from the page, the API (`/api/radiotracking` and `/validate` no longer take a `dashboard` object), the validation and the default `radiotracking.ini`. A `[dashboard]` section in an existing file is not shown or validated, and the next save leaves it out
- The Updates page's Save sent the persist timeout and update countdown unconverted (only Save & Restart converted them from HH:MM), so changing them and pressing Save did not change the config
- Soundscapepipe's Save & Restart skipped the sync of the lure task times that Save does
- Pages no longer leave listeners behind when their tab is left: `config-group-changed` and the schedule page's `hashchange`/`popstate` handlers kept running for removed components
- Saving the schedule, updates or reporting settings showed every message as two toasts (one titled, one without)
- The status page's Restart button for a service was missing: two buttons were in one `<template x-if>`, which renders only its first element. The services card also refreshes from the server after a Start, Stop or Restart, instead of from a cache that could be 5 seconds old
- The audio player on the soundscapepipe settings page no longer flashes "Checking" on every periodic check (the status page's did not)
- BLE config upload (`00003001`) works again: it passed a `config_group` argument the API client does not have (every upload failed) and never sent the `mtime` the API requires; it now forwards `mtime` (default: now) and `force`. HTTP errors of the API reach the BLE client with their status code and reason (e.g. a refused older file) instead of a generic server error
- BLE service logs (`00002004`) answer: the endpoint was an endless `journalctl -f` stream that the gateway could only time out on; the gateway now asks for `follow=false` and gets the last `lines` lines (1 to 1000)
- A systemd action that polkit denies (a configured service that is not on the polkit allow list, such as `chrony`) now answers `403` with systemd's message instead of `500`
- Prevent writing empty or unset optional fields (e.g. `disk_reserve_mb` being written as `null`/`None`) to `soundscapepipe.yml` by filtering none values on model serialization (Issue #6)
- BLE gateway: the device is found reliably when scanning. It advertised at the kernel default of 1280 ms, so a scanner with a 3-10 s timeout missed it in most attempts (7-9 of 40 3-second scans found it on a Pi 3 and a Pi 5); it now advertises at 100 ms (`MinInterval`/`MaxInterval` of the LE advertisement; 37-40 of 40)
- BLE gateway: one aborted or malformed write no longer disables the write characteristics until the service is restarted. A request that arrives in several writes was collected in one buffer per characteristic that never emptied, so after a client disconnected mid-upload every later request, from any client, was silently ignored. The buffer is now per connection and dropped when it disconnects or has been idle for 15 s; a request that can never become valid JSON (or exceeds 2 MiB) is answered with an error (`400`/`413`) instead of being waited on, and the discard is logged
- BLE gateway: it registers itself with BlueZ again when BlueZ loses it. After a bluetoothd restart (or a released advertisement) the service stayed `active` but no longer advertised, so the device could not be found until the service was restarted by hand. A supervisor now re-registers the GATT application, advertisement and pairing agent when bluetoothd returns or the advertisement is released, checks every 10 s that BlueZ still advertises, retries with a growing delay, and pings the systemd watchdog only while it is healthy or recovering. It also starts when the API is not reachable yet (requests fail until it is) instead of exiting
- BLE gateway: a slow or unreachable API no longer stalls the whole gateway. Requests ran synchronously on the single main loop, so one request waiting for the API (up to its 30 s timeout) blocked every other connection and D-Bus call (a call into the gateway took 29.9 s instead of 0.01 s). They now run on a background event loop with one shared HTTP client; a write returns at once and its response follows as notifications, requests of one connection stay in order, a response is dropped if its connection closed meanwhile, and a read the API does not answer within 4 s (BlueZ gives up after about 5 s) is answered with a "timed out" error in the metadata
- BLE gateway: responses are chunked to the connection's real MTU instead of always 20 bytes (a 2.6 kB status read took 133 notifications, now 6 at MTU 517). The MTU is taken from the options BlueZ passes with each call (the old code asked for a `Device1.MTU` property that does not exist) and chunks are capped at 512 bytes, the largest attribute value: BlueZ reports an MTU of 517 but trims every notification to 512 bytes
- Web shell: an open shell no longer stalls every other request. The terminal was polled with a blocking 100 ms `select()` on the event loop (API requests took up to 105 ms instead of 6 ms); it is now watched by the event loop. A closed shell gets SIGHUP (SIGKILL only if it ignores that) and is reaped instead of staying behind as a zombie. Output split inside a multi-byte character is no longer garbled. A second connection to a running session id is refused
- Log streams end when the browser disconnects. uvicorn drops writes to a closed connection silently, so a `journalctl -f` for a quiet service kept running indefinitely after its log viewer was closed (one per view)
- Web UI components were initialized twice (Alpine calls `init()` itself, and the templates called it again via `x-init`), which doubled requests and timers. Their cleanup was wired to a non-existent `x-destroy` directive and never ran, so every tab switch left another set of polling timers behind (after 6 switches, 137 instead of 36 requests per 25 s on the status page). Cleanup is now Alpine's `destroy()`, and the status page also stops its timer, service subscription and map
- Server mode: the token refresh on a `401` threw a `TypeError` (a URL string added to a `WeakSet`) instead of refreshing and retrying the request
- Server mode: OIDC login and token refresh no longer turn their own errors into `500`. An unavailable OIDC handler answers `503`, and a user who lost access gets `403 Access denied` on refresh instead of a server error
- Privileged operations that time out report the timeout. Once `pkexec` has made the process root, `pi` cannot kill it, so the timeout surfaced as a `PermissionError` and the stuck process ran on. The root process now ends itself after 60 s (longer than the caller's 30 s)
- A scheduled reboot can no longer be lost: its task was only weakly referenced by the event loop and could be garbage-collected before it ran. A failing `systemctl reboot` is now logged
- `/api/system-status` answers in a few milliseconds instead of about 0.57 s. It no longer blocks the server for 100 ms to measure CPU usage (it reports usage since the previous call), and asks `tsupdate status` (a 0.5 s Python start) once instead of on every 5 s poll, since the booted partition and the boot method do not change while the system runs
- The status page loads the radiotracking and soundscapepipe configs once per refresh instead of twice
- A downloaded config bundle carries `/boot/firmware/authorized_keys`, the file a bundle upload writes (copied to `~/.ssh/authorized_keys2` at boot). It carried the operator's own `~/.ssh/authorized_keys` instead, so a downloaded bundle did not upload back unchanged
- The web UI asks for `/api/server-mode`, `/api/available-services` and `/api/system-status` once on the first page load instead of twice each (10 instead of 13 requests). Components that are left while still loading no longer start their refresh timers afterwards, and a status page left during its map setup no longer breaks the map of the next one. SSH key service actions show their toast with the right type

### Removed

- `huaweicheck` from the default systemd service list: tsOS runs the Huawei / Brovi E3372 sticks in modem mode under ModemManager and no longer ships the service
- `radiotracking` and `soundscapepipe` from the default systemd service list: they belong to the tsOS-vhf and tsOS-audio images, which add their own services to the list. On tsOS-base the services card no longer lists units the station does not have

## [2026.7.1] - 2026-07-14

### Added

- Brownout recovery settings in the schedule configuration UI
- `mqttutil.conf` support with a Reporting settings panel
- `huaweicheck` and `wificheck` services to the default systemd service list
- BAT GM90IP microphone to the audio device catalog
- GitHub Actions workflow to build and push Docker images on branch and tag pushes
- Changelog documenting project history

## [2026.4.4] - 2026-04-17

### Changed

- Updated MBART model name in species configuration

## [2026.4.3] - 2026-04-14

### Fixed

- Label JSON formatting for species configuration

## [2026.4.2] - 2026-04-14

### Changed

- Updated YOLOBat species list and hints

## [2026.4.1] - 2026-04-13

### Added

- tsupdate configuration provisioning and settings panel
- tsupdate `config.zip` upload support
- Automatic copy of `tsconfig.yml` to the configured location when missing

### Changed

- Default analog frontend gain set to high
- Docker images published to ZOT registry

## [2026.3.3] - 2026-03-31

### Fixed

- Broken Jinja template renderer

### Added

- Manual workflow dispatch for Docker builds

## [2026.3.2] - 2026-03-30

_No user-facing changes._

## [2026.3.1] - 2026-03-25

### Added

- Wi-Fi client (station) mode with connection priority
- AudioProtoPNet classifier with feature flag
- Mdas and Malc species to `yolobat_species.json`
- New YOLOBat model version

### Changed

- Config path configurable via environment variable
- FAT32 mtime truncation logic aligned with filesystem behaviour
- App disabled by default in server mode

## [2026.2.4] - 2026-02-27

### Added

- Analog frontend gain selection for soundscapepipe
- System reset options

### Changed

- Input sanitization no longer runs on every keystroke
- Updated Python dependencies

### Fixed

- Wi-Fi capabilities queried system-wide instead of per-device
- Config group parameter lost during save

### Removed

- Unused authentication path

## [2026.2.3] - 2026-02-11

### Fixed

- Config group parameter lost when switching configuration tabs

## [2026.2.2] - 2026-02-10

### Added

- Automatic periodic refresh of OIDC access tokens

## [2026.2.1] - 2026-02-04

### Added

- OIDC authentication via Authentik
- CLI for applying configuration zip archives (`tsconfig` entry point)
- Auto-deploy of configs when saving from the web UI
- Radiotracking and soundscapepipe status panels on the status page
- dmesg / kernel log viewer
- Async subprocess execution for system commands

### Changed

- Auto-deploy logic moved from frontend to backend
- Status page sections extracted into reusable components
- Expert mode settings handling improved
- Server mode label fallbacks
- Network connectivity display made more user-centric
- Shell modal: focus on open, close on exit code 0
- Log status indicator styling

### Fixed

- Tracker mode no longer depends on authentication
- Incorrect quote escaping in shell commands
- Wrong pip group syntax in packaging

### Removed

- Reboot protection toggle
- Unused function in server mode module

## [2026.1.2] - 2026-01-28

### Added

- Auto-deploy of configs when saving (initial frontend implementation)

## [2026.1.1] - 2026-01-09

### Added

- tsupdate configuration panel
- Config group selector
- Tryboot status display
- Maintenance schedule integration for tsupdate

### Changed

- Schedule service renamed from `schedule` to `tsschedule`
- SSH keys management reflects `ssh.service` state
- UI refinements in tsschedule and tsupdate sections
- Server mode adaptation for multi-station deployments

### Fixed

- Infinite spinner on empty service logs
- Reboot spinner not stopping after reboot completed

### Removed

- `sudo` usage for privileged operations

## [2025.11.2] - 2025-11-17

### Added

- Config group selector for server mode

## [2025.11.1] - 2025-11-13

### Added

- Network configuration panel with NetworkManager integration
- Netplan-based network configuration
- Wi-Fi expert settings
- ModemManager service and modem details section
- SSH key management improvements
- VHF Signals dashboard link
- Config version status API
- Lean Bluetooth protocol with `0x7473` service serial announcement
- Forceful config overwrite via Bluetooth

### Changed

- Reboot initiated with 10-second delay
- Systemd target handling improved
- Temperature sensor name formatting
- File upload mtime matching made consistent
- Logging logic restructured
- Signal quality styling on status page

### Fixed

- Empty model paths in server mode

## [2025.10.2] - 2025-10-17

### Added

- Centralized geolocation handling via `/etc/geolocation`
- Config upload tab and versioned config-zip logic
- Upload handlers for all configuration file types
- SSH authorized keys configuration
- Bluetooth config gateway with chunked data transfer
- Server mode versioning
- Toast notification system

### Changed

- Schedule tab renamed to Settings
- Schedule and soundscapepipe UI redesign
- Map styling and location picker fixes
- Lat/lon removed from schedule and soundscapepipe (centralized instead)
- `cmdline.txt` updated for hostname; authorized keys synced
- Config update timestamps default to UTC
- Soundscapepipe audio device logic repaired

### Fixed

- BLE startup race condition
- Wrong REST API endpoint for zip upload
- Permission errors for authorized keys
- Config file upload endpoint
- Smaller map UI issues

### Removed

- Enable/disable toggle from schedule settings
- Shell REST endpoints (replaced by modal shell)

## [2025.10.1] - 2025-10-14

### Added

- Server mode for multi-station configuration management
- Dockerfile and GitHub Actions CI for container builds
- `TSCONFIG_BASE_URL` support for reverse-proxy subpath deployment
- Swagger UI for API documentation
- Config upload API endpoints
- Refactored, modular JavaScript architecture

### Changed

- Audio device configuration refactored for tracker mode
- Legacy API endpoints removed

## [2025.8.0] - 2025-08-19

### Changed

- Storage usage display refactored on status page

## [2025.7.0] - 2025-07-31

### Added

- Dynamic hostname updates
- Stream player on status page
- Soundscapepipe `disk_reserve_mb` parameter
- Channel strategy configuration
- Species group configuration with YOLOBat species hints
- Service enable/disable toggles on status page
- Datetime and hardware details on status dashboard
- Buttons with status indication in service list

### Fixed

- Inconsistent latitude/longitude handling

## [2025.6.0] - 2025-06-04

Initial release of the tsOS Configuration Manager, replacing sysdweb.

### Added

- Web-based configuration manager built on FastAPI, Bootstrap 5, and Alpine.js
- Schedule configuration with astronomical events and interactive Leaflet map
- Radio tracking (RTL-SDR) configuration panel
- Soundscapepipe configuration with species selection, lure entries, and model paths
- System monitoring status page with CPU, memory, disk, and temperature metrics
- Systemd service management: start, stop, restart, and live log streaming
- System reboot with confirmation dialog
- Expert mode for advanced settings across all sections
- Configuration download and save/reload buttons
- Modal shell terminal (xterm.js) for remote command access
- Reboot protection toggle
- Locally served static assets (JS, CSS, vendor libraries)
- BLE gateway for wireless API access via Bluetooth GATT
