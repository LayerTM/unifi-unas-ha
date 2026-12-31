# Changelog

All notable changes to this project are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.11.5] - 2026-12-31

### Fixed

- **A console that cannot be reached is reported in readable text.** With a
  pinned certificate the reason shown for a failed set-up or update contained
  the description of an internal Python object. It now names the host, the port
  and the cause.

## [1.11.4] - 2026-12-09

### Fixed

- **Setting up the integration no longer fails with "invalid credentials" on
  consoles that refuse a login carrying an earlier session cookie.** A user
  reported that UniFi OS 6 answers such a login with `403`. The shared session
  kept the cookie of the first login (the configuration check), so the login at
  set-up, after a `401` and on re-authentication was refused. Every login now starts without the console's
  earlier cookies.
- **A share's storage quota is correct.** The console reports the quota in
  decimal gigabytes (`3000` is 3 TB), which was read as bytes, so the quota
  sensor showed a value a billion times too small. `-1` still means no quota.

## [1.11.3] - 2026-12-03

### Fixed

- **The console's device card follows its firmware.** The card showed the version
  read when the integration was set up, so a console updated while Home Assistant
  kept running kept the old version until the next reload. It is now updated as
  soon as a poll reports a different version.
- **An offered version older than the installed one is no longer shown as the
  latest.** The console can report an older version than it runs when the
  release channel trails the installed build; the update entities then showed a
  "latest" below the installed version. The latest version is now never older
  than the installed one, for UniFi OS and for UniFi Drive.

## [1.11.2] - 2026-11-26

### Changed

- **A short console interruption is now less likely to make every entity
  unavailable.** When a request during a poll gets no answer (a timeout or a
  dropped connection) or a `502`, `503` or `504`, it is sent once more after 15
  seconds, or half the scan interval if that is shorter. Requests failing at the
  same moment share that one wait, so a console that is really away is reported
  at the first poll as before, later by the wait (plus one request timeout when
  it does not answer at all). Longer interruptions still make the entities
  unavailable. Setup and control actions are not repeated.
- The `aiounas` library has `UnasClient.allow_one_retry()` and `cancel_retry()`;
  without a call to the first it retries nothing, as before.

### Fixed

- Device descriptions are no longer edited or unpacked as dictionaries. Home
  Assistant 2026.12 reports that use, and 2027.12 removes it. Devices, their
  names and their link to the hub are unchanged.

## [1.11.1] - 2026-11-26

### Fixed

- **One failing request no longer makes every entity unavailable.** Only the
  storage and device-info requests decide the whole update. When any other
  request fails (for example the console answers the network throughput request
  with a server error, or a request times out), only the entities that depend on
  it become unavailable, and they come back with the next successful poll. The
  log gets one warning naming the request and one message when it recovers.
- **A failing request during startup no longer removes entities or delays
  setup.** Only a refusal (or a reading the console does not have) leaves a
  reading out. A server error, a timeout or a dropped connection on any request
  other than storage and device info now keeps its entities: the integration
  starts, and they stay unavailable until the request answers. Before, such a
  failure could remove entities or hold back the whole setup. With a local
  account, a `500` is a server error, not a refusal; only an API key is refused
  that way, and the `aiounas` library raises `UnasApiError` for a `500` to a
  local account instead of `UnasCapabilityError`.
- The fan profile selector appears as soon as fan control answers, even when it
  failed during startup.

### Changed

- A supplementary reading that the console fails or refuses to answer now shows
  its entities as *unavailable* rather than *unknown*.

## [1.11.0] - 2026-11-26

### Added

- **Backup readings.** Diagnostic sensors for the number of Drive backup tasks
  (remote and Microsoft 365 together), whether the console's own auto-backup is
  on, and how often it runs. They read configuration only; whether a backup
  succeeded is not reported. They appear when the console serves the readings
  and are simply absent otherwise, never a setup or re-authentication failure.

- **Storage pool operations and health.** Each pool reports the progress of a
  running rebuild, sync, expansion, repair or data scrub; whether a scrub
  schedule is on, when the last scrub finished, its result, and when the next
  one runs; and `at risk` and `file-system issue` binary sensors. A pool the
  console reports at risk (including the bad-block detection of UniFi OS 6.0.11)
  or with file-system errors also raises a repair, which goes away by itself
  when the condition clears. The integration never starts a file-system repair.

- **Controls refuse clearly while a critical operation runs.** From UniFi OS
  6.0.11 the console refuses a reboot, shut-down or install that would
  interrupt a critical operation such as a RAID rebuild or a firmware install.
  The buttons and update entities now say so and name the operation, instead
  of reporting a generic failure. The console's override is never sent.

- **Integration categories for the Home Assistant Marketplace.** The manifest
  declares `computers_network.nas_servers` and `computers_network.monitoring`,
  so the integration is listed with NAS devices and monitoring tools.

### Changed

- **Installation and removal describe the Home Assistant Marketplace.** From
  Home Assistant 2026.11 the integration is installed and uninstalled under
  Settings → Marketplace; the HACS steps remain for earlier releases.
- **Follows the Home Assistant 2026.11 contract for setting up and unloading.**
  On Home Assistant 2026.11 and later, setup and unload signal success the new
  way, and a failed unload is raised with its reason instead of returned as
  false. Home Assistant still accepts the old form from custom integrations, so
  nothing changes in use today; this follows the contract before that ends.
  Releases down to 2025.8 keep the form they require.

### Fixed

- **A routine data scrub no longer turns on `Storage problem`.** The binary
  sensor came on for any pool state other than healthy, so every scheduled
  scrub raised it. A scrub leaves redundancy intact and now counts as healthy;
  a sync, rebuild, expansion or repair, a pool at risk, bad blocks and
  file-system errors still turn it on.

- **The `aiounas` library requires aiohttp 3.9.2 and, for the CLI, typer 0.13.**
  With aiohttp 3.9.0 and 3.9.1 the certificate-authority TLS mode did not verify
  the console's certificate: those releases do not honour `ssl=True` on a
  request. typer 0.12 allows any click release, and its options stop working
  with click 8.3 and later. Every other minimum is unchanged, and CI now tests
  the library on the oldest version each dependency allows.

## [1.10.1] - 2026-11-09

### Fixed

- **A console that is still starting no longer leaves the integration failed.**
  When Home Assistant started or reloaded the integration while the console was
  booting, updating or restarting, the console answered with its web page instead
  of data. Setup then ended in an error that Home Assistant never retries, so the
  entities stayed unavailable until the entry was reloaded by hand. Setup is now
  retried automatically, with increasing delays, until the console answers.

## [1.10.0] - 2026-10-22

### Added

- **A drive at risk raises a repair.** When the console reports a drive as at
  risk, Settings → System → Repairs shows *Disk N of <console> may be failing*
  with the bay, model, state and the reasons given. The notice is withdrawn when
  the drive recovers or is removed, and when the entry is unloaded. An empty bay
  on a NAS that is not fully populated never raises one. The serial number is not
  part of the text.

### Fixed

- **A disk sub-device names its maker, not its part number.** A drive whose
  model string does not start with the maker's name (every Seagate drive, such
  as `ST12000VN0008-2YS101`, and bare WD part numbers) was listed as made by its
  own model. The maker is now read from a known leading word (`WDC`, `WD`,
  `HGST`, `TOSHIBA`, `Seagate`, `Samsung`) or part-number prefix (`ST` followed
  by a digit, `WD` followed by a digit or `_` as in `WD_BLACK`); a model that
  names neither is listed under Ubiquiti, as the other sub-devices are. The
  library exposes it as `Disk.vendor`.

## [1.9.1] - 2026-10-15

### Fixed

- **Sub-device hub link survives `DeviceInfo` becoming a dataclass.** Home
  Assistant 2026.11 turns `DeviceInfo` from a `TypedDict` into a dataclass. The
  check that picks `via_device_id` over the removed `via_device` now reads
  `DeviceInfo.__annotations__`, which both forms have, instead of
  `__optional_keys__`, which only a compatibility layer keeps.

### Changed

- **Update entities say what they update.** Settings → Updates lists device
  updates under the integration's name, so a UniFi OS firmware offer read like an
  update of this integration. The two update entities are now named **UniFi OS
  firmware** and **UniFi Drive app**, the update row shows that name before the
  version (for example `UniFi OS firmware 6.0.11`), and the update details name
  the release channel the offered version comes from (for example
  `Release channel: release candidate`). Entity IDs of existing installations do
  not change.

## [1.9.0] - 2026-10-08

### Added

- **Storage read rate and Storage write rate** sensors: the disk throughput of
  the whole NAS, as the console's own 5-minute average, enabled by default — so
  sustained disk activity (a backup churning through small files, for example)
  shows up without enabling per-disk sensors. They need local-account auth; an
  API key is refused this reading. The console reports one series for the whole
  system and leaves its IOPS fields empty, so there are no per-pool or IOPS
  sensors.

### Fixed

- **Connection errors always name their cause.** A request that timed out was
  logged as `Error fetching unifi_unas_rest data:` with nothing after the colon;
  it now reads, for example,
  `GET /proxy/drive/api/v2/storage: TimeoutError`. The same applies to reading
  the console's certificate and to signing in.
- **An unreachable console no longer asks for the password again.** With
  username/password auth, a network failure while signing in — or a console
  that answered the sign-in with a server error, a redirect to its web UI, a
  request timeout or a rate limit while booting or updating — was treated as
  rejected credentials,
  so Home Assistant opened a re-authentication flow for a console that was only
  unavailable. It now marks the entities unavailable and
  retries. Signing in is also bounded by the same timeout as every other
  request, instead of waiting as long as the connection allows.

## [1.8.7] - 2026-09-11

### Changed

- **Related disk, pool and share readings now share a leading word**, so they
  sort next to each other in entity lists, as the console's own readings
  (*Storage used*, *Network receive*) always have:

  | device | before | now |
  |---|---|---|
  | disk | Read rate, Write rate | Transfer read rate, Transfer write rate |
  | pool | Capacity, Used, Usage | Storage total, Storage used, Storage usage |
  | share | Usage, Quota | Storage used, Storage quota |

  Pools and shares now use the console's words for the same quantities, so a
  given word means the same thing on every device — before, *Usage* was a
  percentage on a pool and an amount of data on a share.
  - **Existing entity IDs do not change**, so automations and dashboards keep
    working. Only the displayed names change.
  - **A name you gave an entity yourself still takes precedence.**
  - **New installations** get the new words in the entity ID as well — for
    example `sensor.unas_2_disk_1_transfer_read_rate`.

## [1.8.6] - 2026-09-11

### Changed

- **Requires Home Assistant 2025.8 or later** (previously 2025.3). The options
  flow now uses `OptionsFlowWithReload`, which Home Assistant introduced in 2025.8.
- **Disk, pool and share devices now carry the console's name**, as the console's
  own device always has: *UNAS 2 Disk 1*, *UNAS 2 Pool 1*, *UNAS 2 Backups*
  instead of *Disk 1*, *Pool 1*, *Backups*. Entities take their names from their
  device, so they could not be found, filtered or grouped by console, and two
  consoles produced identically named disks.
  - **Existing entity IDs do not change**, so automations and dashboards keep
    working. What changes on an existing installation is the display name, which
    gains the console's name.
  - **A name you gave a device yourself still takes precedence.**
  - **New installations** get the console's name in the entity ID as well — for
    example `sensor.unas_2_disk_1_temperature` — so a second console no longer
    needs a `_2` suffix.

### Fixed

- **Reconfiguring, re-authenticating or accepting a certificate sets the entry
  up once, not twice.**
  The integration kept an update listener that reloaded the entry, while
  reconfigure and re-authentication already ask Home Assistant to reload it.
  Both fired, so every such change ran setup twice — visible as each startup
  log line appearing twice. Home Assistant reports this combination as breaking
  in 2026.12, but the first reload removed the listener before that check ran,
  so the warning never appeared. The listener is gone; Home Assistant now
  performs the single reload for options changes too, and only when the options
  actually changed.

## [1.8.5] - 2026-09-11

### Fixed

- **An empty drive bay is no longer reported as a disk at risk.** A NAS that is
  not fully populated lists its empty bays alongside its drives, with the state
  `empty`. Such a bay was counted as unhealthy, so a 4-bay console with 3 drives
  showed one disk at risk, turned the hub's *Storage problem* sensor on, and
  marked the empty bay's own *Problem* sensor on. An empty bay is now never at
  risk; a present drive that is not healthy still is. The empty bay also no
  longer counts towards the average disk temperature.

## [1.8.4] - 2026-09-11

### Fixed

- **An entity you customised is no longer removed when your authentication
  narrows.** Since 1.8.3 an entity whose reading an entry's authentication can
  no longer reach is removed from the registry instead of left `unavailable` —
  and removing the registry row removes whatever you set on it. Such an entity
  is now kept if you renamed it, gave it an icon, labels, categories or its own
  area, hid or disabled it yourself, added a voice alias, or (on Home Assistant
  2026.2 or later) edited its entity ID. It shows as `unavailable` until you
  delete it or widen the authentication again; untouched entities are still
  removed as before.

## [1.8.3] - 2026-09-11

### Fixed

- **Changing an entry's authentication no longer leaves the readings it lost
  behind as `unavailable` rows.** Reconfiguring from a local account to an API
  key narrows what the console will serve, so the platforms stop creating
  entities for shares, accounts, firmware detail, notifications and logs — but
  everything the wider authentication had created stayed in the entity
  registry, showing as `unavailable` for good. On a real entry that was 61 of
  103 rows, each of them reading as a fault rather than as a setting. The
  registry is now pruned at setup to what the current authentication can
  actually produce, by the same rule and in the same place as the control
  entities, which had this fixed for them in 1.8.1.

### Changed

- **Diagnostics report every reading and name the ones out of scope**, so
  "why is this entity missing" can be answered from a downloaded report rather
  than from a log line that a default installation does not record.

## [1.8.2] - 2026-09-11

### Fixed

- **Setting up with an API key no longer fails on a console that refuses one
  read with 401.** UniFi OS scopes an API key to device-level readings and
  refuses the rest, but the status it picks for that refusal depends on the
  firmware: 403 and 500 on UniFi OS 5.1.19 with Drive 4.3.6, 401 on 5.1.33 with
  Drive 4.4.9. A 401 was read as a bad credential, so setup failed with
  `unauthorized for /api/notifications`, Home Assistant asked for the key again,
  the form validated it against a reading the key *can* reach and reported
  success, and setup failed again on the same endpoint — a loop with no exit.
  A refusal of one supplementary reading is now treated as what it is: that
  reading is unavailable, and the rest of the integration sets up normally. A
  credential that reaches nothing at all still fails, as it must.
- **The readings an API key cannot reach are now named in the log**, instead of
  showing only as entities that never appear. README carries the same list as a
  table.

## [1.8.1] - 2026-09-10

### Fixed

- **A control action refused because the certificate changed now says so.** It was
  reported as "could not reach the UNAS" — the mismatch is a connection error by
  inheritance — which sends the user to check cables and firewalls while hiding
  the one thing to look at. The console is reachable; it is presenting a
  different certificate, and the message now names both fingerprints.
- **A console that cannot be reached during reconfigure returns to the
  reconfigure form**, not to the first-time setup form. Both collect the same
  fields, so the step was the only signal, and landing on the setup form made it
  look as though the existing entry had been lost.
- **Turning control actions off now removes their entities instead of leaving them
  unavailable.** The control platforms create nothing when writes are not
  available, but whatever they created on an earlier run stayed in the entity
  registry, so Home Assistant showed a permanently `unavailable` row for every
  button and for the fan selector — which reads as a fault rather than as a
  setting that was switched off. The same applies to an entry using API-key auth,
  which cannot write at all.

## [1.8.0] - 2026-09-10

### Security

- **The console's certificate is now trusted on first use instead of ignored.**
  A UniFi OS console serves a self-signed certificate, so CA verification cannot
  succeed against one, and the previous answer was to switch verification off
  entirely — which also removed any assurance that the host answering was the
  console. Setup now reads the certificate once, shows its SHA-256 fingerprint so
  it can be compared against the console's own, and afterwards accepts only that
  certificate. A console with a real certificate can be verified against the CA
  store instead, and accepting any certificate remains available for setups where
  neither works.

  When the certificate changes, a repair notification shows the saved and the
  offered fingerprint side by side and lets you accept the new one. It is
  deliberately not a re-authentication prompt: the credentials are still valid,
  and asking for a password at the moment something may be impersonating the
  console teaches exactly the wrong reflex. A mismatch during login is classified
  the same way — previously it would have surfaced as "invalid credentials",
  because the underlying error is a subclass of the one that carries those.

  This is trust on first use, and the limit is worth stating plainly: it assumes
  the first contact is not already intercepted, so it is not equivalent to a
  certificate signed by a real authority. Showing the fingerprint for comparison
  is what closes that gap. The change covers the Home Assistant integration; the
  CLI and MCP server still default to an unverified connection and now take
  `UNAS_CERT_FINGERPRINT` or `UNAS_VERIFY_SSL` to do better.

  Existing entries keep the behaviour they had; nothing changes under them on
  upgrade. One that verifies nothing raises a repair offering the one-time switch
  to pinning. They are not migrated silently, because pinning whatever the console
  happened to serve during an upgrade would record a certificate nobody looked at.

### Fixed

- **One version number.** Three files stated it and they had drifted apart —
  `1.7.5` in the integration manifest, `1.7.4` in the package metadata, `1.7.2` in
  the library, against a released `v1.7.5`. The package version is now read from the
  manifest, the file Home Assistant and HACS actually show and the one a release tag
  is cut from, so a release changes it in one place. The library's `__version__` is
  gone rather than corrected: nothing read it, it was documented nowhere, and the
  package is not published — a copy that only ever drifts.

### Changed

- **The oldest supported Home Assistant is tested, not just claimed.** The
  integration suite now runs against two cores: the floor declared in `hacs.json`
  and the newest release. The floor is read from that file in CI, so the version
  advertised and the version proved cannot drift apart, and the matching test
  harness is resolved from its own metadata rather than from a list kept by hand.

- **Integration coverage is a build gate**, set to the level measured on this code
  rather than a target, and compared against the real figure — coverage rounds
  before comparing by default, which let a threshold pass on a project that had not
  reached it.

- **The MCP server runs on the current SDK.** Version 2 renamed `FastMCP` to
  `MCPServer` and moved it, so the old import stopped resolving; the dependency was
  capped below 2 rather than following it. The server is ported and the cap is gone —
  the extra now asks for `mcp>=2`, checked against both 2.0.0 and 2.1.1. Tool names,
  arguments and the write-confirmation gate are unchanged.

- **Installation is through the HACS default list.** The integration was accepted into
  it, so no custom repository has to be added first — the badge and the installation
  steps said otherwise and now match. No code change; this ships with the next release.

- **Workflow actions are pinned to a commit, and dependency updates are proposed
  automatically.** `actions/checkout` and `actions/setup-python` now reference the
  commit behind the release rather than a moving tag — `setup-python` was a major
  behind — and a Dependabot configuration proposes updates for both the Python
  dependencies and the actions weekly, with no version held back by rule.

  The `hassfest` and HACS validators stay on their branch on purpose: they check
  against what Home Assistant and HACS require today, so pinning them would freeze
  the check rather than the code it runs.

- **The package declares the Python versions it is actually tested on** — 3.13 and
  3.14 were in the CI matrix but missing from the metadata.

- **The test-suite fails on any deprecated Home Assistant API, not only the one that
  was known about.** Core announces a deprecation through three fixed log sentences
  of its own; the integration suite now watches those sentences for every test,
  rather than asserting the absence of one API's warning in one test. An API core
  deprecates next year turns the suite red the first time the floating test harness
  carries that release, naming the call site in core's own words — with nothing to
  add here in advance. The suite also treats `DeprecationWarning` as an error, which
  covers what the standard library and the runtime dependencies deprecate through
  Python's own channel instead of through logs.

  Verified against Home Assistant 2026.9.1: nothing here is deprecated today, on a
  run exercising 97–100% of every integration module. The guard is checked in both
  directions — it fails when core really does report, and it re-reads core's source
  so that a rewording turns the suite red instead of silently blinding it.

## [1.7.5]

### Changed

- **Sub-devices are attached to the hub by device-registry id, not by identifiers.**
  Home Assistant 2026.8 replaced `DeviceInfo(via_device=…)` with `via_device_id` and
  removes the old key in **2027.8**; until then core logs a warning naming this
  integration every time a device is created that way — 47 of them in one run of the
  integration test-suite (core de-duplicates per call site, so a running Home
  Assistant shows the line rather than the count).
  `async_setup_entry` now registers the hub device before the platforms load, so a
  hub id exists to point at, and every disk / pool / share sub-device carries it.

  **No new minimum Home Assistant version.** Which spelling to send is asked of
  `DeviceInfo` itself rather than of a version number, so the 2025.3 floor is
  unchanged and nothing needs revisiting when the old key is finally removed. The
  hub device definition also lives in one place now, shared by the hub entities and
  by setup, instead of being written twice.
- **The Home Assistant test harness floats instead of being pinned exactly.** The
  `==0.13.340` pin held CI on Home Assistant 2026.6 while users ran 2026.9, so the
  deprecation warnings core logs against this integration could not appear in any
  test run — the warning above reached a user before it reached the build. It is a
  floor now, and the integration suite asserts that no deprecation is reported.

## [1.7.4]

### Fixed

- **The `ha` extra is resolvable again across the declared Python range.** It pulls
  a Home Assistant test harness that requires **Python 3.14.2**, while the library
  itself supports 3.12+, and the dependency carried no marker saying so. `pip` never
  noticed — it resolves for the one interpreter it runs on — but a universal resolver
  (`uv`) correctly reported the whole project as unsatisfiable, so `uv run` failed in
  a checkout. The requirement now carries
  `; python_full_version >= '3.14.2'`, which states that fact once.

### Documentation

- **README, *Data updates*:** "an authentication failure triggers re-authentication"
  no longer describes what the code does. It now says what actually counts as one —
  only a 401 that survives a re-login — and that a booting/updating console is
  treated as unavailable and retried.
- **README, *Troubleshooting*:** an entry for the symptom itself, "it keeps asking to
  re-authenticate but the credential still works", naming the version that fixes it
  and the entry reload that clears the stale repair.
- **docs/API.md:** a new *Responses that are not the API* section recording what the
  console answers while the application behind the proxy is down, and why redirects
  are not followed.
- The **quality-scale badge** now reads *self-reported*. `quality_scale` was dropped
  from the manifest in 1.7.3 precisely because it reads as an official rating; a
  badge claiming the same thing was the same claim in another place.

## [1.7.3]

### Fixed

- **The integration no longer loses authorization on its own.** The transport
  classified two non-authorization conditions as auth failures, and the coordinator
  turns any auth failure into `ConfigEntryAuthFailed` — which Home Assistant treats
  as terminal: polling stops and the entry waits for a manual re-authentication that
  never becomes necessary, because the credential was valid the whole time. This is
  the defect behind a repair notice reading *"Authentication expired"* that reappears
  around firmware updates.
  - A **2xx carrying the console's web UI instead of JSON** was reported as
    "session may have expired". It means the console is not serving the API — it is
    booting, updating or restarting. It is now a retryable `UnasApiError`. A
    session-based login still gets its one re-login attempt first, since the body
    may genuinely be a login shell.
  - **Redirects are no longer followed.** `aiohttp` follows them by default; a
    UniFi OS console can answer an API path with a redirect to its web UI while the
    application behind the proxy is down, and following it produces a
    `200 text/html` indistinguishable from an expired session. Redirects now surface
    as a `UnasApiError` naming the target, so the cause is visible in the log.

### Changed

- **Minimum Home Assistant lowered from 2026.6.0 to 2025.3.0.** The floor was far
  above what the code needs and hid the integration from everyone on an older
  release. 2025.3.0 is the release that introduced `AddConfigEntryEntitiesCallback`,
  the newest core API in use — measured against the Home Assistant sources at each
  tag, with every other imported symbol confirmed present there.
- **`quality_scale` removed from the manifest.** It is a Home Assistant core field,
  is not evaluated for custom integrations, and read as an official rating. Raised
  by a HACS maintainer on the sibling integration; the same applies here.
- **`mcp` extra pinned to `<2`.** mcp 2.x renamed `FastMCP` to `MCPServer`, which
  broke the unpinned install of the optional MCP server.


## [1.7.2] — 2026-07-02

### Changed

- Hardened the CI secret/PII scanner: alongside the existing UniFi-specific
  patterns (MACs, serials, direct-connect domains), it now also catches generic
  credentials and personal data — Anthropic/GitHub/Slack/AWS/Google keys, private
  key blocks, `/Users/` paths, gmail addresses, and private LAN IPs
  (private RFC-1918 ranges). Example hosts in the CLI/smoke docs were switched from
  a real-LAN-looking private-range address to the documentation range `192.0.2.10`.

### Changed

- CI: the HACS validation now runs **without** the `ignore: brands` key. Since Home
  Assistant 2026.3, custom integrations serve their brand icon in-repo
  (`custom_components/unifi_unas_rest/brand/`) via the brands proxy, and the HACS
  action validates it directly — so the ignore is no longer needed. No functional
  change to the integration.

## [1.7.0] — 2026-07-02

Live write-verification against real hardware.

### Removed

- **Scheduled-snapshots switch** (added in 1.3.0). A live test showed the only
  candidate write — `PATCH /drives/{id}` with `protections.snapshotEnabled` —
  returns `2xx` but is **silently ignored** by the device (the value never
  changes, confirmed with a delayed read on a fresh session). Rather than ship a
  control that does nothing, it is removed; the read-only *Snapshots* binary
  sensor remains. `aiounas.UnasActionClient.set_share_snapshots()` is removed too.

### Verified

- **Firmware install** is confirmed against live hardware: the endpoint is
  reachable, owner-account auth is accepted, and it safely refuses with `409` when
  no update is available (no install/reboot is triggered).

## [1.6.0] — 2026-07-02

Quality scale raised to **platinum** — the top tier.

### Changed

- `quality_scale`: **gold → platinum**. All platinum rules are met: the client is
  fully async (`async-dependency`), the integration injects Home Assistant's shared
  aiohttp session (`inject-websession`), and CI enforces `mypy --strict` on both the
  library and the integration (`strict-typing`). No code behaviour change.

## [1.5.0] — 2026-07-02

Quality scale raised to **gold**.

### Added

- **Reconfigure flow**: change host, port, TLS or credentials for an existing
  entry without deleting it (the device MAC must still match).
- **Dynamic devices**: disks, pools and shares that appear at runtime get their
  entities without a reload; sub-devices that vanish can be deleted from the
  device page (`async_remove_config_entry_device`).
- **Documentation**: supported devices, supported functions, use cases, data-update
  behaviour, known limitations, troubleshooting, and automation examples.

### Changed

- **Translated error messages** for every control action (shared `errors.py`
  helper + an `exceptions` block in the translations).
- High-churn sensors (network and per-disk throughput) are now **disabled by
  default**; enable them per entity if wanted.
- `quality_scale`: **silver → gold**.

## [1.4.0] — 2026-07-02

Quality scale raised to **silver**.

### Added

- Error-path tests for every write platform (button, select, switch, update) and
  the config-flow and coordinator error branches, bringing every integration
  module to ≥95% line coverage (the vendored `aiounas` client keeps its own 90%+
  suite).

### Changed

- `quality_scale` is now **silver** (all silver rules done or exempt): the
  `test-coverage` rule is satisfied and `parallel-updates` was already in place.

## [1.3.0] — 2026-07-02

Snapshot control and a published quality self-assessment.

### Added

- **Scheduled-snapshots switch** per share (opt-in control, session auth): toggles
  the share's `snapshotEnabled` flag. The UNAS local REST API exposes no snapshot
  list/create endpoint — an extensive read-only probe found only this per-share
  flag — so scheduling is the sole snapshot control surface. The write path is
  inferred from the confirmed share resource and is **not yet verified against live
  hardware**; it is off unless control actions are enabled.
- **`quality_scale.yaml`** and a `quality_scale: bronze` manifest declaration
  documenting the integration against Home Assistant's Integration Quality Scale.
- `PARALLEL_UPDATES` declared on every platform (0 for the read-only coordinator
  platforms, 1 for the write platforms).
- `aiounas`: `UnasActionClient.set_share_snapshots()`.

## [1.2.0] — 2026-07-02

Privacy-safe activity insight. Three additional session-only endpoints are read
strictly as aggregates — counts, categories and timestamps — so no notification
or log content is ever parsed, returned, stored or logged.

### Added

- **Applications sensor** (session-only): the number of installed UniFi OS
  apps/integrations, with a name→version map as attributes (from the full
  `/api/system` payload).
- **Recent events sensor** (session-only): a count of recent notifications with a
  per-category breakdown (e.g. `admins`, `backups`, `updates`) as attributes, and
  a **Last event** timestamp sensor — derived from `/api/notifications`. The
  notification bodies (`event_data`, `cef_log`, titles) are personal data and are
  never parsed or retained.
- **Log entries sensor** (session-only): a count of recent activity-log entries
  from `/proxy/drive/api/v2/systems/logs`; the log payloads are never retained.
- `aiounas`: `Application`, `NotificationSummary` and `LogSummary` models;
  `UnasClient.get_notification_summary()` / `get_log_summary()`; `notifications`
  and `logs` capability probes.

### Security

- The new endpoints are session-scoped; an API key is denied (`403`/`500`) and the
  sensors are simply absent. Each summary discards every content field at parse
  time, so PII cannot reach entity state, attributes, diagnostics or logs.

## [1.1.0] — 2026-07-01

Richer monitoring plus update entities and a fan-mode selector. All new read
paths were verified against real hardware.

### Added

- **Sensors**: per-disk read/write rate; pool data-scrubbing status; last-boot
  (timestamp) and network link speed; a privacy-safe **account count**
  (session-only — read from the `total` field; the account list, which is PII,
  is never parsed, returned, stored, or logged).
- **Per-share sub-devices** (session-only): usage, quota, member count and
  encryption sensors, plus snapshot-enabled and remote-backup binary sensors.
- **Update entities** for UniFi OS and the Drive app (session-only): installed
  and latest versions, with an Install button when control actions are opted in
  (an owner account is required to install). Versions are normalized so the same
  release in a different format does not read as an available update.
- **Fan-mode selector** (opt-in control) using the hardware-verified
  `{"profile": …}` payload.
- **CLI/MCP**: a `fan` command, `status --json`, and an `update-drive-app`
  command; MCP gains confirmation-gated `set_fan_profile` and `update_drive_app`
  write tools and a `get_fan_profile` read tool.

### Security

- The account-count feature reads only the count; individual user accounts are
  never exposed. Session-only entities are created only under username/password
  auth; API-key configs are unaffected.

## [1.0.0] — 2026-07-01

First stable release. Builds on the read-only foundation (0.1.0) with opt-in
control, a CLI and MCP server, per-pool sensors, and integration branding.

### Added

- **Opt-in control (write) layer** (`UnasActionClient`, kept separate from the
  read-only client): reboot, shutdown, UniFi OS firmware update, Drive-app
  update, and fan profile. The fan write payload is verified against hardware
  (`PUT {"profile": <cooling|default|quiet>}`).
- **Home Assistant control buttons** (reboot / shutdown / updates) behind an
  `enable_controls` option (default off). Created only for username/password
  auth — an API key is read-only; power and firmware need an owner account.
  Refusals surface a clear "insufficient permissions" message.
- **`unifi-unas` CLI** and **`unifi-unas-mcp` MCP server** over the shared
  client, behind a unified safety model: reads are open; writes require explicit
  confirmation (CLI `--yes` or prompt; MCP an opt-in env var plus `confirm=true`).
- **Per-pool sub-devices**: RAID level, status, usage, capacity and used space
  per storage pool.
- **Branding**: an in-repo brand icon (shown in Home Assistant) and MDI entity
  icons via `icons.json`.
- **Richer device page**: the UNAS is a `hub` with a MAC connection, a
  "Visit device" link to the console, and per-disk serial numbers.
- **CI**: hassfest and HACS validation.

### Security

- Control actions are opt-in and off by default; they need session auth (an
  owner account for power/firmware), never an API key.
- No user/account entities are exposed (accounts are personal data).
- Credentials stay in the Home Assistant config entry; diagnostics redact
  serials and credentials.

## [0.1.0]

First release. Non-invasive, read-only monitoring of the Ubiquiti UniFi UNAS
over the local UniFi OS / Drive REST API — no SSH, nothing installed on the NAS.

### Added

- `aiounas` async client library:
  - Dual auth: API key or local-account session, with automatic reauth.
  - GET-only transport with typed error mapping.
  - Typed models for disks/SMART, pools/RAID, CPU/memory, network, shares, and identity.
  - Capability probe that reports which endpoints the current credential can read.
- `unifi_unas_rest` Home Assistant integration:
  - UI config flow offering API key or local account, with reauthentication.
  - `DataUpdateCoordinator` local polling.
  - Sensors for storage, RAID, CPU, memory, network, and versions, plus per-disk
    SMART sub-devices.
  - Connectivity and problem binary sensors.
  - Redacted diagnostics.
- `docs/API.md`: reverse-engineered reference for the UNAS local REST API.
- Repository PII/secret guard (pre-commit + CI). CI runs the library on
  Python 3.12–3.14 and the integration on Python 3.14 against a real Home
  Assistant install.

### Security

- Read-only; no write endpoints are called.
- Least-privilege friendly: use a scoped API key or a restricted local account.
- Credentials stay in the Home Assistant config entry; diagnostics redact serials
  and credentials.
