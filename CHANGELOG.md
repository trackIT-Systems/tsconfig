# Changelog

All notable changes to tsconfig are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project uses [Calendar Versioning](https://calver.org/) (`YYYY.M.PATCH`).

## [Unreleased]

### Added

- BLE protocol reference for client developers (`docs/ble-protocol.md`). The README's BLE usage and protocol sections, which described an old format, now link to them
- `GET /api/systemd/logs/{service}` takes `follow=false` (a bounded plain-text answer, no stream) and `lines` (1 to 5000, default 200)
- BLE config upload takes optional `mtime`, `force` and `encoding` (`base64` or `utf-8`)
- Verification of file modification times (`mtime`) and filesystem synchronization (`sync`) on configuration updates

### Changed

- `test_ble_client.py` no longer overwrites the device's config files by default: the config upload is sent with an old `mtime` and expects the refusal, the zip upload and real uploads need `--write-destructive`; the service action test restarts `mqttutil` instead of `chrony`
- Restrict 'maintenance' schedule entries to fixed clock times (HH:MM) and disable astronomical relative references
- Allow selecting and retaining 'No output device' (disabled) in the Soundscapepipe UI even when no output hardware is detected or list of devices is empty. The Expert Mode field is left blank when disabled, resolving to 'none' in memory and completely omitted from `soundscapepipe.yml` on disk (Issue #5)

### Fixed

- BLE gateway: an adapter that cannot be powered (blocked by rfkill) no longer gets the gateway restarted by the systemd watchdog every 2 minutes; it waits for the adapter, logs that once and keeps retrying the registration
- BLE config upload (`00003001`) works again: it passed a `config_group` argument the API client does not have (every upload failed) and never sent the `mtime` the API requires; it now forwards `mtime` (default: now) and `force`. HTTP errors of the API reach the BLE client with their status code and reason (e.g. a refused older file) instead of a generic server error
- BLE service logs (`00002004`) answer: the endpoint was an endless `journalctl -f` stream that the gateway could only time out on; the gateway now asks for `follow=false` and gets the last `lines` lines (1 to 1000)
- Prevent writing empty or unset optional fields (e.g. `disk_reserve_mb` being written as `null`/`None`) to `soundscapepipe.yml` by filtering none values on model serialization (Issue #6)
- BLE gateway: the device is found reliably when scanning. It advertised at the kernel default of 1280 ms, so a scanner with a 3-10 s timeout missed it in most attempts (7-9 of 40 3-second scans found it on a Pi 3 and a Pi 5); it now advertises at 100 ms (`MinInterval`/`MaxInterval` of the LE advertisement; 37-40 of 40)
- BLE gateway: one aborted or malformed write no longer disables the write characteristics until the service is restarted. A request that arrives in several writes was collected in one buffer per characteristic that never emptied, so after a client disconnected mid-upload every later request, from any client, was silently ignored. The buffer is now per connection and dropped when it disconnects or has been idle for 15 s; a request that can never become valid JSON (or exceeds 2 MiB) is answered with an error (`400`/`413`) instead of being waited on, and the discard is logged
- BLE gateway: it registers itself with BlueZ again when BlueZ loses it. After a bluetoothd restart (or a released advertisement) the service stayed `active` but no longer advertised, so the device could not be found until the service was restarted by hand. A supervisor now re-registers the GATT application and advertisement when bluetoothd returns or the advertisement is released, checks every 10 s that BlueZ still advertises, retries with a growing delay, and pings the systemd watchdog only while it is healthy or recovering. It also starts when the API is not reachable yet (requests fail until it is) instead of exiting
- BLE gateway: a slow or unreachable API no longer stalls the whole gateway. Requests ran synchronously on the single main loop, so one request waiting for the API (up to its 30 s timeout) blocked every other connection and D-Bus call (a call into the gateway took 29.9 s instead of 0.01 s). They now run on a background event loop with one shared HTTP client; a write returns at once and its response follows as notifications, requests of one connection stay in order, a response is dropped if its connection closed meanwhile, and a read the API does not answer within 4 s (BlueZ gives up after about 5 s) is answered with a "timed out" error in the metadata
- BLE gateway: responses are chunked to the connection's real MTU instead of always 20 bytes (a 2.6 kB status read took 133 notifications, now 6 at MTU 517). The MTU is taken from the options BlueZ passes with each call (the old code asked for a `Device1.MTU` property that does not exist) and chunks are capped at 512 bytes, the largest attribute value: BlueZ reports an MTU of 517 but trims every notification to 512 bytes
- `/api/system-status` answers in a few milliseconds instead of about 0.57 s. It no longer blocks the server for 100 ms to measure CPU usage (it reports usage since the previous call), and asks `tsupdate status` (a 0.5 s Python start) once instead of on every 5 s poll, since the booted partition and the boot method do not change while the system runs
- The status page loads the radiotracking and soundscapepipe configs once per refresh instead of twice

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
