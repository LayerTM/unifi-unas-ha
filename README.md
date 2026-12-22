<h1 align="center">UniFi UNAS for Home Assistant (non-invasive)</h1>

<p align="center">
  <em>Agentless monitoring — and opt-in control — for the Ubiquiti UniFi UNAS in Home Assistant.<br>
  Talks to the UniFi OS console over HTTPS only — no SSH, no packages installed on the NAS, no on-device agent.</em>
</p>

<div align="center">

[![release](https://img.shields.io/github/v/release/LayerTM/unifi-unas-ha?sort=semver&color=41BDF5)](https://github.com/LayerTM/unifi-unas-ha/releases)
[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://github.com/hacs/default)
[![quality scale: platinum (self-reported)](https://img.shields.io/badge/quality%20scale-platinum%20(self--reported)-8A2BE2)](custom_components/unifi_unas_rest/quality_scale.yaml)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2025.8%2B-41BDF5?logo=home-assistant&logoColor=white)](https://www.home-assistant.io/)
![License: MIT](https://img.shields.io/badge/license-MIT-blue)

[![tests](https://github.com/LayerTM/unifi-unas-ha/actions/workflows/tests.yml/badge.svg)](https://github.com/LayerTM/unifi-unas-ha/actions/workflows/tests.yml)
[![ha-integration](https://github.com/LayerTM/unifi-unas-ha/actions/workflows/ha-integration.yml/badge.svg)](https://github.com/LayerTM/unifi-unas-ha/actions/workflows/ha-integration.yml)
[![hassfest](https://github.com/LayerTM/unifi-unas-ha/actions/workflows/hassfest.yml/badge.svg)](https://github.com/LayerTM/unifi-unas-ha/actions/workflows/hassfest.yml)
[![hacs](https://github.com/LayerTM/unifi-unas-ha/actions/workflows/hacs.yml/badge.svg)](https://github.com/LayerTM/unifi-unas-ha/actions/workflows/hacs.yml)
[![lint](https://github.com/LayerTM/unifi-unas-ha/actions/workflows/lint.yml/badge.svg)](https://github.com/LayerTM/unifi-unas-ha/actions/workflows/lint.yml)
[![secret-scan](https://github.com/LayerTM/unifi-unas-ha/actions/workflows/secret-scan.yml/badge.svg)](https://github.com/LayerTM/unifi-unas-ha/actions/workflows/secret-scan.yml)
[![hygiene](https://github.com/LayerTM/unifi-unas-ha/actions/workflows/hygiene.yml/badge.svg)](https://github.com/LayerTM/unifi-unas-ha/actions/workflows/hygiene.yml)
[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-support-FFDD00?logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/layertme)

</div>

---

## Why this integration

It reads disk health, temperatures, RAID/pool status, capacity, CPU, memory, and throughput — the same data SSH-based tools expose — but entirely through the console's local REST API, so the NAS is left untouched.

| | This project | `cardouken/homeassistant-unifi-unas` | `memphi2/ha-unifi-drive` |
|---|:--:|:--:|:--:|
| No SSH or packages on the NAS | ✅ | ❌ | ✅ |
| Read-only by default | ✅ | ❌ | partial |
| API-key auth (no password stored) | ✅ | ❌ | partial |
| Disk SMART / CPU / memory sensors | ✅ | via SSH | partial |

## How it works

The UniFi UNAS runs UniFi OS, whose Drive application exposes a local REST API behind the console reverse proxy (`https://<host>/proxy/drive/api/...`). The integration authenticates locally and polls that API. See [`docs/API.md`](docs/API.md) for the exact endpoints.

Two authentication methods are supported; pick one during setup:

- **API key** (recommended) — created in the UniFi OS UI. Authorizes core NAS, disk-health, and system telemetry, and cannot read user or share PII.
- **Local account** (username + password) — everything the API key can read, plus shares, snapshots, and backup visibility.

## Entities

Everything is grouped under one hub device (the UNAS), with a sub-device per disk, per pool and (with local-account auth) per share. Each sub-device is named after the console — *UNAS 2 Disk 1*, *UNAS 2 Pool 1* — so its entities can be told apart when there is more than one UNAS.

![The UNAS hub in Home Assistant: its sub-devices, the hub sensors, a share and a disk](assets/screenshots/hub-devices.gif)

- **Storage** — used / total / free, usage %, RAID level, storage status, pool count.
- **System** — CPU usage %, CPU temperature, memory usage %, network throughput, link speed, last boot, UniFi OS and Drive app versions.
- **Storage throughput** *(local-account auth)* — storage read and write rate of the whole NAS, the console's own 5-minute average; enabled by default, so sustained disk activity is visible without per-disk sensors.
- **Backups** *(local-account auth)* — diagnostic sensors: the number of Drive backup tasks (remote and Microsoft 365 together), whether the console's own auto-backup is on, and how often it runs. These report configuration, not results: whether a backup succeeded or when the last console backup ran is not read.
- **Health** — disks-at-risk count, average disk temperature, a `storage problem` binary sensor, and a connectivity (`online`) binary sensor.
- **Per disk** — temperature, transfer read/write rate, power-on hours, health score, bad sectors, state, and a per-disk `problem` binary sensor.
- **Repairs** — a drive the console reports as at risk also raises a notice in **Settings → System → Repairs** naming the bay and model (never the serial number); so does a pool the console reports at risk (for example bad blocks on its array: the console recommends a data scrub) or with file-system errors. Each notice goes away by itself when the condition clears; an empty bay never raises one. Repairing a file system can lose data, so the integration points to UniFi Drive and never starts it.
- **Per pool** — RAID level, status, storage total / used / usage %, the progress of a running rebuild, sync, expansion, repair or scrub (unknown while none runs), `at risk` and `file-system issue` binary sensors, and data scrubbing: status, whether a schedule is on, the last run's time and result (`optimal`, `repaired`, `critical`, `interrupted`, `aborted_manual`, `aborted_skipped`) and the next run's time.
- **Per share** *(local-account auth)* — storage used / quota, member count, encryption, and snapshot / remote-backup binary sensors (remote backup is the flag the Drive app reports for the share; since Drive 4.4.25 remote NAS backups are set up in Site Manager, and the sensor has been verified only for shares without one). A privacy-safe **account count** is also exposed (only the number of accounts — never the accounts themselves).
- **Updates** *(local-account auth)* — **UniFi OS firmware** and **UniFi Drive app** update entities for the console itself, with the release channel the offered version comes from (install requires opt-in controls with an owner account). Home Assistant lists them in **Settings → Updates** under this integration's name; updates of the integration itself come from the Marketplace (HACS before Home Assistant 2026.11). An **Applications** sensor lists installed apps/integrations and their versions.
- **Activity** *(local-account auth)* — recent-event count (with a per-category breakdown), latest-event time, and recent-log-entry count. Only counts, categories and timestamps are read — notification and log **bodies are personal data and are never retained**.

Requires **Home Assistant 2025.8+** — the release that introduced
`OptionsFlowWithReload`, the newest core API this integration uses.
Development and CI run against the current release. Configuration is through the UI (host, port, TLS, and auth method); re-authentication is supported.

## Installation

This integration is in the default community catalog, so no custom repository is needed.

1. Install it:
   - **Home Assistant 2026.11 and later:** **Settings → Marketplace**, search for
     **UniFi UNAS (non-invasive)**, open it and select **Install**. A first
     install loads without a restart; when Home Assistant needs one, a repair
     asks for it.
   - **Earlier releases:** **HACS**, search for **UniFi UNAS (non-invasive)**,
     download it and restart Home Assistant.
2. **Settings → Devices & Services → Add Integration → UniFi UNAS**, then complete the flow:
   - **Host / Port** of the UNAS console, and how to trust its certificate:
     - **Trust this console's certificate** (default) — the certificate the
       console is serving is shown to you once, and from then on the integration
       accepts only that one. Compare it with the fingerprint the console shows
       before accepting it.
     - **Verify against a certificate authority** — for a console on which you
       installed a certificate from a real authority.
     - **Accept any certificate** — no assurance the host answering is your
       console. Only for a setup where the other two cannot work.
   - **Authentication** — an API key (recommended, read-only) or a local account.

Use a least-privilege credential — an API key or a dedicated limited local admin — rather than your owner account.

The `aiounas` client is bundled inside the integration and has no external dependencies (Home Assistant already ships `aiohttp` and `yarl`), so the Marketplace or HACS installs everything. See [`docs/API.md`](docs/API.md) for the API reference.

## Removal

1. **Settings → Devices & Services → UniFi UNAS**, open the ⋮ menu on the integration entry and choose **Delete**. This removes the config entry and all its devices and entities; the stored credential is discarded.
2. Optional — remove the integration itself, then restart Home Assistant:
   - **Home Assistant 2026.11 and later:** **Settings → Marketplace**, open the ⋮
     menu on **UniFi UNAS (non-invasive)** and choose **Uninstall**.
   - **Earlier releases:** **HACS → UniFi UNAS (non-invasive) → Remove**.

Nothing is written to or left on the NAS, so no cleanup is needed on the device side.

## Security & privacy

- Read-only by default; control actions are opt-in and off by default, and need username/password auth (an owner account for power/firmware) — never an API key.
- The console's certificate is **pinned**: the one it serves at setup is recorded, and any other is refused. Because UniFi OS ships a self-signed certificate, this is *trust on first use* — it assumes the first contact is not already intercepted, and it is not equivalent to a certificate signed by a real authority. That is exactly why the fingerprint is shown during setup: compare it with the one the console displays, and the assumption stops being one.
- User accounts are never exposed as entities (they are personal data).
- Credentials live only in the Home Assistant config entry; nothing is sent to third parties.
- A secret/PII scanner (`scripts/secret_scan.py`) runs in pre-commit and CI, and diagnostics are redacted.

## Control actions (opt-in)

Off by default. Enable **Configure → Enable control actions** to add buttons for **reboot, shut down, install UniFi OS update, install Drive-app update**, a **fan-mode selector**, and the **Install** buttons on the update entities. Controls require **username/password** auth — an API key is read-only, and **power/firmware need an owner/admin account**; a refused action reports a clear permissions error. While the console runs a critical operation (UniFi OS 6.0.11+: for example a RAID rebuild or a firmware install), it refuses reboot, shut-down and installs, and the error names the operation in the way. The console's override is never sent: wait for the operation to finish.

> Snapshot control is intentionally **not** offered: the UNAS API exposes no writable snapshot endpoint (a live test showed the only candidate write is silently ignored). The read-only *Snapshots* binary sensor reflects each share's scheduled-snapshot flag.

Quality: the integration self-reports against Home Assistant's Integration Quality Scale at the **platinum** tier (see [`quality_scale.yaml`](custom_components/unifi_unas_rest/quality_scale.yaml)) — fully async, injects Home Assistant's shared HTTP session, and enforces `mypy --strict` in CI.

## Supported devices

Any Ubiquiti console running **UniFi OS with the UniFi Drive application** and reachable on your LAN. Verified against a UniFi UNAS console (model `UNAS2B`) on **UniFi OS 6.1.12 (release candidate) / Drive 4.7.13 (release candidate)**; other UniFi OS consoles that host the Drive app (including the UNAS Pro) are expected to work but have not been verified. Devices are identified by their MAC, so a single Home Assistant can monitor several consoles.

Not supported: cloud-only access (UniFi Site Manager), and consoles without the Drive app (there is no storage API to read).

## Supported functions

- **Monitoring** (either auth method): storage capacity/usage, pool & RAID status, per-disk SMART health (temperature, power-on hours, health score, bad sectors, read/write rate), CPU/memory, network throughput, UniFi OS & Drive versions, update availability, last boot, and link speed. See [Entities](#entities) for the full list.
- **With a local account**: storage read/write throughput of the whole NAS, per-share usage/quota/members/encryption and snapshot/remote-backup status, a privacy-safe account count, and privacy-safe activity aggregates (recent events, last event, log-entry count).
- **Opt-in control** (local account): reboot, shut down, install updates, and fan-mode selection.

## Use cases

- **Health alerting** — a failing drive shows up in Repairs on its own; to be notified elsewhere, automate on the `storage problem` / per-disk `problem` binary sensors, `disks at risk`, or a disk temperature threshold before data loss.
- **Capacity planning** — track storage usage % and per-share usage over time in the HA history/statistics.
- **Presence-aware power** — shut the NAS down when everyone leaves and no backups are running, then reboot on a schedule.
- **Dashboards** — surface RAID status, temperatures, and throughput on a storage dashboard.

## Data updates

The integration **polls** the console's local REST API (`local_polling`) on a fixed interval — **30 seconds** by default, adjustable per entry under **Configure**. Every entity is served from a single shared coordinator fetch, so the poll cost does not grow with the number of entities. Only two requests decide the whole poll: storage and device info. If either fails, every entity becomes *unavailable* (the **Online** sensor turns off instead). Any other request that fails (a server error, a timeout, a dropped connection or a refusal) makes only the entities that depend on it *unavailable* until a later poll succeeds:

| Request | Entities that depend on it |
| --- | --- |
| Network throughput | network receive and transmit |
| Shared drives | the share devices' entities |
| User count | users |
| Console system info | applications, the UniFi OS and Drive updates, console auto-backup and its frequency |
| Fan control | the fan profile selector |
| Notifications | recent events, last event |
| Logs | log entries |
| Storage throughput | storage read and write rate |
| Backup tasks | backup tasks |

Before a poll gives up on a request that got no answer (a timeout or a dropped connection) or a `502`, `503` or `504`, it sends it once more after 15 seconds (half the scan interval if that is shorter). The requests failing at that moment share that one wait, and any that fails later in the same poll is not repeated. A short interruption of the console therefore does not show up at all. A longer one makes the entities *unavailable* at the first poll that meets it, later than it would otherwise by the wait and, when the console does not answer at all, by one more request timeout (15 seconds). Setup is not repeated this way: Home Assistant retries it by itself. Control actions are never repeated by the integration.

The log gets one warning naming the request when it starts failing, and one message when it works again. A changed certificate on any request still fails the whole poll and raises a repair.

**Only a rejected credential asks you to re-authenticate.** A console that is booting, updating or restarting answers differently — a page of HTML where JSON belongs, or a redirect to its web UI — and that is treated as *unavailable*, so the poll simply retries and recovers on its own. A local-account session still gets one silent re-login first, since such a response can also be a genuine login page. Re-authentication is requested only for a 401 that survives that re-login.

## Known limitations

- **API-key auth is device-scoped.** UniFi OS authorizes an API key for device-level readings only, and refuses the rest — with `403`, `500` or `401` depending on the firmware, all meaning the same thing. The integration sets up with what the key does reach and creates no entities for the rest. Switching an existing entry to an API key removes the entities it can no longer read — except any you customised (renamed, icon, labels, area, hidden, disabled, voice alias, edited entity ID), which stay as `unavailable` so nothing you set is lost. Downloaded diagnostics name the readings that are out of scope:

  | Reading | API key | Local account |
  |---|---|---|
  | Storage, pools, disks and SMART | yes | yes |
  | CPU, memory, network, fan, uptime | yes | yes |
  | Shares (usage, quota, members, snapshots) | no | yes |
  | Account count | no | yes |
  | Firmware and Drive-app updates | no | yes |
  | Notifications and log activity | no | yes |
  | Storage throughput (read and write rate) | no | yes |
  | Console auto-backup setting and frequency | no | yes |
  | Backup task count | not verified (treated as out of reach if refused) | yes |
  | Control actions (reboot, shut down, install, fan) | no | yes, owner account for power and firmware |

- **Snapshots are read-only**: the API exposes only a per-share scheduled-snapshot **flag** (shown as the *Snapshots* binary sensor). There is no snapshot list/create/delete endpoint, and the only candidate write is silently ignored by the device (confirmed by a live test), so no snapshot control is offered.
- **Power/firmware actions require an owner/admin account.** The firmware-install endpoint, auth gating, and its "nothing to update" refusal are verified against live hardware; the actual install-and-reboot path only runs when an update is genuinely available.
- **No cloud**: only local access is supported; the UniFi Site Manager cloud API exposes none of this data.
- **High-churn sensors** (network and per-disk throughput) are **disabled by default** — enable them per entity if you want them. The storage read/write rate is enabled: the console already averages it over 5 minutes, and it is refreshed once per completed 5-minute window rather than on every poll.
- **Storage throughput is system-wide**, not per pool, and there are no IOPS sensors: the console reports one series for the whole NAS, and its IOPS fields are empty on current firmware.
- **Certificate pinning is trust on first use.** It detects a certificate that changes later, and it stops credentials reaching a host presenting a different one. It cannot detect interception that was already in place the first time the console was contacted — only comparing the fingerprint against the console's own display closes that.
- **The CLI and MCP server do not verify anything unless told to** (see below). They are developer tools; the Home Assistant integration pins per entry and is unaffected.

## Troubleshooting

- **"Failed to connect"** — check the host/port and that the console is reachable
  over HTTPS on your LAN.
- **"The console presented a different certificate"** — the integration accepts
  only the certificate recorded when it was set up. A UniFi OS reinstall, a factory
  reset or a reissued certificate all change it legitimately, and a repair
  notification shows you both fingerprints so you can accept the new one. If you
  changed nothing, do not accept it: something else is answering at that address.
- **Shares / account count / activity sensors missing** — you are using API-key auth; see the table under *Known limitations* for what that covers, and reconfigure with a local account (**Configure → Reconfigure**) to expose them. Downloaded diagnostics name the exact list under `readings_out_of_scope`.
- **"Failed to set up: unauthorized for /api/notifications" with an API key** — fixed in **v1.8.2**. UniFi OS 5.1.33 with Drive 4.4.9 refuses an API key on the session-only readings with `401` where earlier firmware used `403`, and earlier versions read that as an invalid credential: setup failed, re-authentication reported success, and setup failed again on the same endpoint. Update to v1.8.2; the key needs no changes.
- **It keeps asking to re-authenticate, but the credential still works** — fixed in **v1.7.3**. Earlier versions read a console that was busy restarting (typically during a firmware update) as an expired session, and Home Assistant treats that as final: polling stops until you click through re-authentication. Update, then reload the entry — reloading also clears the stale *"Authentication expired"* repair.
- **Controls don't appear after enabling them** — controls require **username/password** auth; with an API key the option is rejected. Power and firmware actions additionally need an **owner/admin** account.
- **A control returns an error** — the message states the cause (insufficient permissions, auth failed, a critical operation in progress, or the device rejected it). Owner rights are required for reboot/shutdown/firmware.
- **A removed disk/share lingers as a device** — it goes *unavailable*; delete it from the device page (the integration allows removing sub-devices that no longer exist).
- **Diagnostics** — download redacted diagnostics from the device page (serials and credentials are masked) when reporting an issue.

## Examples

Notify when storage has a problem:

```yaml
automation:
  - alias: UNAS storage problem
    triggers:
      - trigger: state
        entity_id: binary_sensor.unas_storage_problem
        to: "on"
    actions:
      - action: notify.mobile_app_phone
        data:
          title: UNAS storage problem
          message: "Check the NAS — a pool is degraded or a disk is at risk."
```

Warn on a hot disk:

```yaml
automation:
  - alias: UNAS disk too hot
    triggers:
      - trigger: numeric_state
        entity_id: sensor.unas_disk_1_temperature
        above: 60
    actions:
      - action: notify.mobile_app_phone
        data:
          message: "UNAS disk 1 is above 60 °C."
```

## Beyond Home Assistant: CLI & MCP

The same client also powers a command-line tool and an MCP server for scripts, agents and LLMs. Credentials come from the environment (`UNAS_HOST` + `UNAS_APIKEY`, or `UNAS_USER`/`UNAS_PASS`).

TLS trust comes from the environment too, and **defaults to unverified** — unlike the integration, these tools have nowhere to record a certificate you accepted:

| variable | effect |
|---|---|
| `UNAS_CERT_FINGERPRINT=aa:bb:…` | accept only the certificate with that SHA-256 |
| `UNAS_VERIFY_SSL=1` | verify against the system CA store |
| *(neither set)* | accept any certificate |

Read the fingerprint with `unifi-unas fingerprint`, compare it with the one the console's own UI shows, then set it.

```bash
pip install "aiounas[cli]"        # CLI
unifi-unas status                 # storage, disks, system summary
unifi-unas status --json          # machine-readable output
unifi-unas fingerprint            # SHA-256 of the console's TLS certificate
unifi-unas fan                    # show the fan profile
unifi-unas fan quiet              # set it (write — asks for confirmation, or --yes)
unifi-unas reboot                 # write — asks for confirmation (or --yes)

pip install "aiounas[mcp]"        # MCP server for LLMs/agents
unifi-unas-mcp                    # read tools only; set UNAS_MCP_ALLOW_WRITES to expose gated writes
```

**Safety model:** reads are always open; writes require explicit confirmation — the CLI prompts (or `--yes`), and MCP write tools appear only with `UNAS_MCP_ALLOW_WRITES` set **and** each call must pass `confirm=true`.

## Development

Clone the repository and install the library with its development extras:

```bash
pip install -e ".[dev,cli,mcp]"
pip install --require-hashes --no-deps -r .github/ci-tools/requirements.txt   # ruff, mypy
```

Before opening a pull request, run the same checks CI runs:

```bash
ruff check . && ruff format --check .
mypy --strict src/aiounas
pytest --cov=aiounas --cov-report=term-missing --cov-fail-under=90
python scripts/secret_scan.py .
```

The Home Assistant integration has its own checks (needs Python 3.14):

```bash
pip install -e ".[dev,ha]"
pip install --require-hashes --no-deps -r .github/ci-tools/requirements.txt
python scripts/vendor_aiounas.py        # refreshes the bundled copy of aiounas
git diff --exit-code custom_components/unifi_unas_rest/aiounas
mypy --strict --python-version 3.14 custom_components/unifi_unas_rest
PYTHONPATH=. pytest tests_ha/
```

## See also

- [UniFi gateway for Home Assistant](https://github.com/LayerTM/unifi-ucg-fiber-ha) — the same non-invasive approach for UCG-Fiber / UCG / UDM / UXG gateways: WAN, ISP, speedtest, failover and console health.

## License

[MIT](LICENSE) © LayerTM
