# UniFi UNAS local REST API reference

Unofficial, community-documented reference for the local REST API on a Ubiquiti
UniFi UNAS running UniFi OS with the UniFi Drive app. Ubiquiti does not publish
or support this API; paths and payloads may change between firmware versions.
Example values are sanitized (synthetic serials, MACs, UUIDs); replace `<host>`
with your console address.

## Overview

The UNAS runs UniFi OS. The Drive storage app (internal name `drive`) is exposed
behind the console reverse proxy at `https://<host>/proxy/drive/api/...`; a few
device-wide endpoints live under `https://<host>/api/...`.

| Property | Value |
|---|---|
| Transport | HTTPS, port `443` |
| TLS | Self-signed console certificate — pinned by SHA-256 on first use (`TlsMode.FINGERPRINT`), verified against a CA, or unverified |
| Methods used | `GET` only (this reference covers read access) |

## Authentication

Two independent methods work: a **local-account session** (CSRF token + `TOKEN`
cookie) and a **device API key** (`X-API-Key`). Use an API key for read-only
telemetry; use a session only if you need shares. Their differing scope is in the
[capability matrix](#auth-scope-capability-matrix).

### Responses that are not the API

While the application behind the UniFi OS proxy is down — booting, mid firmware
update, restarting — the console can still answer, but with its **web UI** rather
than the API: a `2xx` carrying `text/html`, or a redirect to the UI which
`aiohttp` follows by default and so turns into the same thing. Neither is an
authentication signal, and both are indistinguishable from an expired session if
read as one. The client sets `allow_redirects=False` and classifies both as
*unavailable* (retryable). **A rejected credential is a `401`, and nothing else.**

Measured on a healthy UNAS: unauthenticated API paths answer a clean
`401 application/json` with **no** redirect — so the redirect shape is not
something this device does while its application is up. The sibling gateway
integration measured it directly (`302 → /manage`); the handling here is the same
because the failure it guards against is a property of the UniFi OS proxy, not of
one device.

### Brief interruptions

A `502` (or `503`, `504`) from the UniFi OS proxy means the application behind it
did not answer; on a healthy console such windows have lasted from seconds to
minutes. `UnasClient.allow_one_retry(delay)`, called once per round of reads,
lets a `GET` that got such a status, or no answer, be sent once more after
*delay* seconds. Reads failing during that wait share it; a read sent after it is
not repeated. `cancel_retry()` ends a wait at once. Without the call nothing is
retried; a new allowance ends a wait the previous one still has pending, a
refused certificate is never retried, and this never repeats a write or the login (`aiohttp` itself resends a
`PUT` or `DELETE` whose connection drops, as HTTP allows for idempotent
requests).

### Session (local account)

```
1. GET  https://<host>/
        → read CSRF from response header  X-CSRF-Token

2. POST https://<host>/api/auth/login
        Content-Type: application/json
        X-CSRF-Token: <token from step 1>
        {"username": "...", "password": "...", "rememberMe": true, "remember": true}

        → 200      Set-Cookie: TOKEN=<jwt>; ...
                   response header  X-Updated-CSRF-Token: <new token>
        → 401/403  invalid credentials

3. Every subsequent request:
        Cookie: TOKEN=<jwt>
        X-CSRF-Token: <latest token>
```

Capture `TOKEN` from `Set-Cookie` and send it explicitly: aiohttp's default
cookie jar drops cookies for IP hosts, so it will not persist automatically. On a
`401`, re-run the login once and retry the request.

### API key

Create a key in the UniFi OS UI (name / description / expiry only — scope is
fixed by UniFi OS), then send it on every request. No login or CSRF handshake:

```
X-API-Key: <key>
```

### Auth-scope capability matrix

An API key is **device-scoped and user-agnostic**: it authorizes device-global
telemetry but is denied anything requiring a user context, even when created from
the owner account. The rows below are the scope differences encoded in the test
suite.

| Request | API key | Session |
|---|:--:|:--:|
| `GET /api/system` | short public payload | full payload |
| `GET /proxy/drive/api/v2/storage` | 200 | 200 |
| `GET /proxy/drive/api/v2/systems/device-info` | 200 | 200 |
| `GET /proxy/drive/api/v2/systems/network-io` | 200 | 200 |
| `GET /proxy/drive/api/v2/drives` (shares) | 500 | 200 |
| `GET /proxy/drive/api/v1/users` | 403 | 200 |
| `GET /api/notifications` | 403 | 200 |
| `GET /proxy/drive/api/v2/systems/logs` | 500 | 200 |
| `GET /proxy/drive/api/v1/systems/storage-io-stats` | 403 | 200 |

`/v1/users` is read only for a **count** of local accounts (never the account
list, which is personal data); its denial to an API key is also the clearest
proof that a key is user-agnostic — a key from the owner account is still denied
there. `/api/notifications` and `/systems/logs` are likewise session-scoped and
are read only as **aggregates** (see below).

### Error contract

Non-2xx responses return JSON:

```json
{ "error": { "code": 401, "message": "Unauthorized" } }
```

A write that would interrupt a critical operation (UniFi OS 6.0.11+: for example
a RAID rebuild or a firmware install in progress) is refused with `409` and the
operations in the way:

```json
{
  "code": "CRITICAL_OPERATION_IN_PROGRESS",
  "data": {
    "blockers": [
      { "operationId": "…", "domain": "…", "kind": "…", "description": "…" }
    ]
  }
}
```

`aiounas` raises `UnasOperationBlocked` with each blocker's `description`
(falling back to `kind`, then `domain`). The console accepts an override to
proceed anyway; this library never sends it. Any other `409` (for example a
firmware install with nothing to install) stays a plain `UnasApiError`.

## Endpoints

The client reads these endpoints:

| Method | Path | Returns |
|---|---|---|
| GET | `/api/system` | Device identity + firmware/app versions (short payload for key, full for session) |
| GET | `/proxy/drive/api/v2/storage` | Pools, disks (SMART-derived fields), cache slots |
| GET | `/proxy/drive/api/v2/systems/device-info` | CPU, memory, model, firmware, NIC link |
| GET | `/proxy/drive/api/v2/systems/network-io` | Instantaneous throughput |
| GET | `/proxy/drive/api/v2/systems/fan-control` | Active fan profile |
| GET | `/proxy/drive/api/v2/drives` | Shared drives — **session only** |
| GET | `/proxy/drive/api/v1/users` | Local-account **count** only — **session only** |
| GET | `/api/notifications` | Recent-notification **aggregate** — **session only** |
| GET | `/proxy/drive/api/v2/systems/logs` | Recent-log **aggregate** — **session only** |
| GET | `/proxy/drive/api/v1/systems/storage-io-stats` | System-wide disk throughput — **session only** |
| GET | `/proxy/drive/api/v1/remote-backup/tasks` | Remote backup tasks — only `total` is read |
| GET | `/proxy/drive/api/v2/m365-backup/tasks` | Microsoft 365 backup tasks — only the list length is read |

`GET /proxy/drive/api/v2/systems/fan-control` returns the active fan **profile**
(no RPM): `{"availableProfiles": ["cooling", "default", "quiet"], "currentProfile": "<name>"}`.
Set it with `PUT` and the body `{"profile": "<name>"}` — the write field is
`profile`, **not** the `currentProfile` seen in the GET response (verified against
hardware). Reading accepts an API key; **writing requires session auth** (an API
key returns `500`).

### `GET /api/system`

The short payload (returned to an API key or unauthenticated request) identifies
the device; a MAC-derived value is used as its stable unique id.

```json
{
  "hardware": { "shortname": "UNAS2B" },
  "name": "My UNAS",
  "mac": "AABBCC000001",
  "deviceState": "setup",
  "cloudConnected": true,
  "isSsoEnabled": true
}
```

The **full** payload (session auth) additionally carries firmware and app data
used for update detection:

- `hardware.firmwareVersion` — the **installed** UniFi OS version (e.g. `5.1.19`).
  Note the top-level `firmwareVersion` is empty on real hardware; use this field.
- `firmware.latest.version` — the **latest** UniFi OS version, often formatted
  with a leading `v` and a `+build` suffix (e.g. `v5.1.19+3fbc1da`). Normalize
  both sides (strip `v` and `+build`) before comparing, or an up-to-date device
  reads as having an update.
- `firmware.latest.channel` — the release channel of that latest version
  (`release`, `release-candidate`, ...); `firmware.releaseChannel` is the
  channel the console follows. `firmware.latest._links` points to Ubiquiti's
  cloud firmware service; its changelog link is often not populated, so release
  notes are not available from the console.
- `apps.controllers[]` — installed apps; the entry with `name == "drive"` gives
  the Drive app `version`, its `updateAvailable` (a version string, or null) and
  its `releaseChannel`.
- `uptime` — seconds since boot.

### `GET /proxy/drive/api/v2/storage`

Pools (RAID), physical disks with SMART-derived fields, and cache slots. Per-disk
temperature, power-on-hours and health are available here.

```json
{
  "pools": [
    {
      "number": 1,
      "id": "00000000-0000-4000-8000-000000000001",
      "preferLevel": "raid1",
      "type": "lvm",
      "status": "fullyOperational",
      "capacity": 23991544709120,
      "usage": 8894504435712,
      "activeRaidGroupId": "00000000:00000000:00000000:00000001",
      "raidGroups": [
        {
          "number": 1,
          "id": "00000000:00000000:00000000:00000001",
          "currentLevel": "raid1",
          "configLevel": "raid1",
          "currentProtection": 1,
          "expectedProtection": 1,
          "isSSDCache": false,
          "progress": 0
        }
      ],
      "initializingStatus": "successful",
      "dataScrubbing": {
        "status": "idle",
        "schedule": { "enabled": false },
        "lastTaskRun": null,
        "nextRun": null
      }
    }
  ],
  "disks": [
    {
      "slotId": "1",
      "poolId": "00000000-0000-4000-8000-000000000001",
      "type": "HDD",
      "state": "optimal",
      "rpm": 7200,
      "model": "WDC WUH722424ALE6L4",
      "size": 24000277250048,
      "firmware": "LVGNWHA2",
      "serial": "SN-EXAMPLE-0001",
      "temperature": 47,
      "powerOnHours": 3357,
      "badSectorCount": 0,
      "uncorrectableSectorCount": 0,
      "readErrorRate": 0,
      "smartTestSupported": true,
      "healthScore": 5
    }
  ],
  "cacheSlots": [],
  "expansions": null
}
```

| Path | Type | Meaning |
|---|---|---|
| `pools[].capacity`, `pools[].usage` | int | bytes (decimal) |
| `pools[].status` | str | `fullyOperational` when healthy; an operation: `syncing`, `expanding`, `replacing`, `repairing`, `scrubbing`, `scrubbingPaused`; a problem: `atRisk`, `raidBadBlocksDetected`, `raidBadBlocksAtRisk`, `fileSystemIssue` (and others, e.g. `failed`) |
| `pools[].raidGroups[0].currentLevel` | str | active RAID level, e.g. `raid1` |
| `pools[].raidGroups[0].currentProtection` | int | redundancy count |
| `pools[].activeRaidGroupId`, `pools[].raidGroups[].id` | str | the group whose `progress` (0–100) the running RAID operation reports |
| `pools[].raidBadBlocks.severity` | str | `warning` or `atRisk`; the object is absent while the array has no bad blocks |
| `pools[].dataScrubbing.status` | str | `idle`, `inProgress`, `paused` |
| `pools[].dataScrubbing.progress` | int | 0–100; present while a scrub runs |
| `pools[].dataScrubbing.schedule.enabled` | bool | a scrub schedule is on |
| `pools[].dataScrubbing.lastTaskRun.status` | str | result: `optimal`, `repaired`, `critical`, `interrupted`, `aborted_manual`, `aborted_skipped`; `null` before the first scrub |
| `pools[].dataScrubbing.lastTaskRun.finishedAt`, `pools[].dataScrubbing.nextRun` | str or int | timestamp, ISO-8601 or epoch milliseconds (the Drive UI accepts both); `null` when there is none |
| `disks[].slotId` | str | drive bay id |
| `disks[].state` | str | `optimal` when healthy |
| `disks[].temperature` | int | °C |
| `disks[].powerOnHours` | int | hours |
| `disks[].size` | int | bytes (decimal) |
| `disks[].healthScore` | int | `5` = healthy |
| `disks[].badSectorCount`, `uncorrectableSectorCount`, `readErrorRate` | int | SMART counters |

### `GET /proxy/drive/api/v2/systems/device-info`

CPU load/temperature, memory, model, firmware and NIC link.

```json
{
  "name": "My UNAS",
  "model": "UNAS2B",
  "version": "4.3.6",
  "firmwareVersion": "5.1.19",
  "status": "STATE_RUNNING",
  "cpu": { "currentload": 0.098, "temperature": 66.3 },
  "memory": { "free": 446720, "total": 3970688, "available": 2406848 },
  "networkInterfaces": [
    { "interfaceName": "eth0", "connected": true, "maxSpeed": "2.5 GbE", "linkSpeed": "2.5 GbE" }
  ],
  "usbs": [{ "portId": "1", "connected": false }],
  "sfpAggregation": false
}
```

| Path | Meaning |
|---|---|
| `cpu.currentload` | CPU load as a fraction 0..1 (× 100 for %) |
| `cpu.temperature` | °C |
| `memory.total`, `memory.free`, `memory.available` | KiB |
| `firmwareVersion` | UniFi OS version |
| `version` | Drive app version |

Memory-used percentage is derived from `total − available`.

### `GET /proxy/drive/api/v2/systems/network-io`

Instantaneous throughput in KB/s.

```json
{ "receiveKBPS": 3.62, "transmitKBPS": 15.30, "timestamp": "2026-07-01T10:26:32+02:00" }
```

### `GET /proxy/drive/api/v2/drives` — session only

Shared SMB/NFS drives. An API key is denied here (`500`); use session auth.

```json
{
  "drives": [
    {
      "id": "00000000-0000-4000-8000-000000000011",
      "type": "shared",
      "name": "Share1",
      "status": "active",
      "storagePoolId": "00000000-0000-4000-8000-000000000001",
      "quota": -1,
      "usage": 2670956052480,
      "memberCount": 4,
      "protections": {
        "encryptionStatus": "unencrypted",
        "snapshotEnabled": true,
        "remoteBackupEnabled": false
      }
    }
  ]
}
```

| Path | Meaning |
|---|---|
| `drives[].quota` | quota in decimal gigabytes (`3000` = 3 TB); `-1` = unlimited |
| `drives[].usage` | bytes |
| `drives[].memberCount` | share members |
| `drives[].protections.snapshotEnabled` | bool |
| `drives[].protections.encryptionStatus` | e.g. `unencrypted` |

**Snapshots are read-only over this API.** An extensive read-only probe of
`/proxy/drive/api/v2` found no snapshot list/create/delete/schedule endpoint — only
the per-share `snapshotEnabled` flag (surfaced as the read-only *Snapshots* binary
sensor). `PATCH /proxy/drive/api/v2/drives/{id}` with
`{"protections": {"snapshotEnabled": <bool>}}` returns `2xx` **but silently ignores
the field** — a live flip-and-read-back test (fresh session, delayed read) confirmed
the value never changes. There is therefore **no working snapshot control**, and none
is exposed.

### `GET /api/notifications` — session only

Recent system notifications. An API key is denied (`403`). This client reads the
response **only to derive an aggregate** — a total, a per-`category` count, and
the newest `created_at` timestamp. The notification **bodies** (`event_data`,
`cef_log`, titles) are personal data and are **never parsed or retained**
(`aiounas.models.NotificationSummary`).

```json
[
  { "id": "…", "category": "admins",  "severity": 1, "created_at": "2026-07-02T06:59:20Z" },
  { "id": "…", "category": "backups", "severity": 1, "created_at": "2026-07-02T05:00:00Z" }
]
```

| Retained | Discarded |
|---|---|
| count, per-`category` count, latest `created_at` | every body / message / target field |

### `GET /proxy/drive/api/v2/systems/logs` — session only

Recent activity log. An API key is denied (`500`). Read **only as an aggregate**:
a count and the newest `createdAt`. The log `data` payloads are **never retained**
(`aiounas.models.LogSummary`).

```json
{ "logs": [ { "id": "…", "category": "system", "createdAt": "2026-07-02T06:00:00Z" } ] }
```

### Backup tasks and the console's auto-backup setting

The backup task count is the remote total plus the Microsoft 365 list length.
Both lists must answer; if either is refused or absent on a firmware, the count
is not offered. Measured with a local account: both answer `200`, with
`{"err": null, "type": "…", "data": [], "offset": 0, "limit": 50, "total": 0}`
and `{"tasks": []}` when no task exists. Local and rsync tasks have no readable
list at `v1` or `v2` (`404`).

The console's own auto-backup is read from the full `/api/system` payload
(local account): `autoBackupEnabled` (boolean) and `backupSchedule.frequency`
(`daily`, `weekly` or `monthly`, case varies by firmware; anything else reads as
unknown). An API key gets the short payload without either. When the last
console backup ran is behind a separate account permission and is not read.

### `GET /proxy/drive/api/v1/systems/storage-io-stats` — session only

Disk throughput of the whole system as a time series. Query: `interval` (bucket
length, seconds), `start` and `end` (Unix seconds). The console snaps the window
to **completed** buckets, so `interval=300` with `end - start = 300` returns
exactly one sample: the most recently finished 5-minute average. In a longer
window the newest sample is the last element. `v2` of this path is `404`.

```json
{
  "err": null,
  "type": "single",
  "data": {
    "series": {
      "readKBPS": [31.15],
      "writeKBPS": [547.86],
      "readIOPS": [null],
      "writeIOPS": [null]
    },
    "window": { "samples": 1, "start": 1791193200, "end": 1791193500, "interval": 300 }
  }
}
```

- `readKBPS` / `writeKBPS` — average KB/s over the bucket.
- There is **one series for the whole system**, not one per pool.
- `readIOPS` / `writeIOPS` are `null` in every sample (UniFi OS 5.1.33, Drive
  4.4.17; checked over 7 days of history) and are not read.
- The next bucket completes at `window.end + window.interval`; asking earlier
  returns the same sample (`aiounas.models.StorageIO`).

## Not available over this REST API

- **Fan RPM** — only the profile is exposed (`fan-control`).
- **Per-pool throughput and IOPS** — `storage-io-stats` is system-wide and its IOPS series are empty.
- **Per-process CPU breakdown** — only aggregate `cpu.currentload`.
- **Full SMART attribute tables** — only the summarized counters and health score
  in `/v2/storage`.
- **Storage/NAS/SMART data via other channels** — the UniFi Site Manager cloud
  API and the local Network Integration API expose none of it; SNMP exposes only
  generic CPU/RAM/NIC counters. SSH (22) and the internal Drive port (16080) are
  not reachable off-box on a default UNAS.

Field names map directly to `aiounas.models`.
