"""Immutable typed models parsed from UNAS Drive REST API responses.

Pure parsing + derived properties; no I/O. Field names follow the verified
API schema documented in ``docs/API.md``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

_TB = 1_000_000_000_000
# A share's quota is reported in decimal gigabytes (usage is in bytes).
_BYTES_PER_QUOTA_UNIT = 1_000_000_000
_CHANNEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}")

# A drive's model string as the console reports it (the ATA/NVMe identify model).
# Some vendors lead with their name ("WDC WUH722424ALE6L4", "TOSHIBA MG09ACA18TE",
# "Samsung SSD 870 EVO 1TB"); Seagate, bare WD part numbers and WD's product
# lines do not ("ST12000VN0008-2YS101", "WD120EFBX-68B0EN0", "WD_BLACK SN850X"),
# so the vendor is read from a known leading word first, then from a known
# part-number prefix.
_DISK_VENDOR_WORDS = {
    "WDC": "Western Digital",
    "WD": "Western Digital",
    "HGST": "HGST",
    "TOSHIBA": "Toshiba",
    "SEAGATE": "Seagate",
    "SAMSUNG": "Samsung",
}
_DISK_VENDOR_PART = ((re.compile(r"ST\d"), "Seagate"), (re.compile(r"WD[\d_]"), "Western Digital"))


def _f(value: Any, default: float = 0.0) -> float:
    """Coerce to float; bools and non-numerics fall back to *default*."""
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        return float(value)
    return default


def _i(value: Any) -> int | None:
    """Coerce to int or None (bools are treated as absent).

    Numeric strings (e.g. ``"5000"``, ``"-1"``) are accepted, since some
    firmware encodes numbers as strings.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    return None


def _i0(value: Any) -> int:
    """Coerce to int, defaulting to 0."""
    parsed = _i(value)
    return parsed if parsed is not None else 0


def _s(value: Any, default: str = "") -> str:
    """Return the string value, else *default*."""
    return value if isinstance(value, str) else default


def _b(value: Any) -> bool:
    """True only for a literal boolean True."""
    return value is True


def _dt(value: Any) -> datetime | None:
    """Parse an ISO-8601 timestamp (incl. trailing 'Z'), else None."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _when(value: Any) -> datetime | None:
    """Parse a Drive task timestamp: ISO-8601, or epoch milliseconds.

    The Drive UI hands these fields to one formatter that accepts either form,
    so both are read the same way here.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value / 1000, tz=UTC)
        except (OverflowError, OSError, ValueError):
            return None
    return _dt(value)


def _channel(value: Any) -> str | None:
    """Return a release-channel token (``release-candidate``), else None.

    Anything that is not a short plain token is dropped, so a client never shows
    markup or prose that arrived in this field.
    """
    return value if isinstance(value, str) and _CHANNEL.fullmatch(value) else None


def _norm_version(value: Any) -> str:
    """Normalize a firmware version to a comparable marketing version.

    Strips a leading ``v`` and any ``+build`` suffix so ``5.1.19`` and
    ``v5.1.19+3fbc1da`` compare equal (avoiding a false "update available").
    """
    v = value.strip() if isinstance(value, str) else ""
    if v[:1] == "v" and v[1:2].isdigit():
        v = v[1:]
    return v.split("+", 1)[0]


def _version_key(version: str) -> tuple[int, ...] | None:
    """Order key of a normalized dotted version, or None when it has no numbers."""
    parts: list[int] = []
    for piece in version.split("-", 1)[0].split("."):
        if not piece.isdigit():
            return None
        parts.append(int(piece))
    return tuple(parts) or None


def _not_older(latest: str, installed: str) -> str | None:
    """Return *latest* unless it is older than *installed*, else *installed*.

    The console can offer a version older than the one it runs (a release
    channel that trails the build installed from another); that is not an
    update. A version that cannot be ordered is kept as offered.
    """
    if not latest:
        return None
    offered, running = _version_key(latest), _version_key(installed)
    if offered is not None and running is not None and offered < running:
        return installed
    return latest


@dataclass(frozen=True, slots=True)
class Disk:
    """A physical drive with SMART-derived health fields."""

    slot: str
    pool_id: str
    type: str
    state: str
    model: str
    serial: str
    firmware: str
    size: int  # bytes
    rpm: int
    temperature: int | None  # °C
    power_on_hours: int | None
    bad_sector_count: int
    uncorrectable_sector_count: int
    read_error_rate: int
    health_score: int | None
    smart_test_supported: bool
    read_kbps: int
    write_kbps: int
    risk_reasons: tuple[str, ...]

    @property
    def is_healthy(self) -> bool:
        return self.state.lower() == "optimal" and not self.risk_reasons

    @property
    def is_present(self) -> bool:
        """False for a bay the console lists with no drive in it.

        A NAS that is not fully populated reports its empty bays in `disks`
        alongside the drives, with state ``empty``. Such a bay has no health to
        speak of, and every figure it carries (a zero temperature, a zero size)
        describes the absence of a drive rather than a drive.
        """
        return self.state.lower() != "empty"

    @property
    def is_at_risk(self) -> bool:
        """A drive that is present and not healthy. An empty bay is never at risk."""
        return self.is_present and not self.is_healthy

    @property
    def size_tb(self) -> float:
        return round(self.size / _TB, 2)

    @property
    def vendor(self) -> str | None:
        """The drive maker named by the model string, or None when it names none we know.

        Never the model itself: a part number such as ``ST12000VN0008-2YS101``
        is not a manufacturer.
        """
        words = self.model.split()
        if not words:
            return None
        if (name := _DISK_VENDOR_WORDS.get(words[0].upper())) is not None:
            return name
        return next(
            (name for part, name in _DISK_VENDOR_PART if part.match(words[0].upper())), None
        )

    @classmethod
    def from_api(cls, d: dict[str, Any]) -> Disk:
        reasons = d.get("riskReasons") or []
        return cls(
            slot=_s(d.get("slotId")),
            pool_id=_s(d.get("poolId")),
            type=_s(d.get("type")),
            state=_s(d.get("state")),
            model=_s(d.get("model")).strip(),
            serial=_s(d.get("serial")),
            firmware=_s(d.get("firmware")),
            size=_i0(d.get("size")),
            rpm=_i0(d.get("rpm")),
            temperature=_i(d.get("temperature")),
            power_on_hours=_i(d.get("powerOnHours")),
            bad_sector_count=_i0(d.get("badSectorCount")),
            uncorrectable_sector_count=_i0(d.get("uncorrectableSectorCount")),
            read_error_rate=_i0(d.get("readErrorRate")),
            health_score=_i(d.get("healthScore")),
            smart_test_supported=_b(d.get("smartTestSupported")),
            read_kbps=_i0(d.get("readKBPS")),
            write_kbps=_i0(d.get("writeKBPS")),
            risk_reasons=tuple(str(r) for r in reasons),
        )


# Pool states, as the console's own UI groups them.
_POOL_SCRUBBING = frozenset({"scrubbing", "scrubbingPaused"})
_POOL_RAID_OPERATIONS = frozenset({"syncing", "expanding", "replacing", "repairing"})
_POOL_AT_RISK = frozenset({"atRisk", "raidBadBlocksDetected", "raidBadBlocksAtRisk"})
_POOL_FILESYSTEM_ISSUE = "fileSystemIssue"


@dataclass(frozen=True, slots=True)
class RaidGroup:
    """A RAID group within a pool."""

    number: int
    current_level: str
    config_level: str
    current_protection: int
    expected_protection: int
    is_ssd_cache: bool
    progress: int
    id: str = ""

    @classmethod
    def from_api(cls, d: dict[str, Any]) -> RaidGroup:
        return cls(
            number=_i0(d.get("number")),
            current_level=_s(d.get("currentLevel")),
            config_level=_s(d.get("configLevel")),
            current_protection=_i0(d.get("currentProtection")),
            expected_protection=_i0(d.get("expectedProtection")),
            is_ssd_cache=_b(d.get("isSSDCache")),
            progress=_i0(d.get("progress")),
            id=_s(d.get("id")),
        )


@dataclass(frozen=True, slots=True)
class Pool:
    """A storage pool."""

    number: int
    id: str
    prefer_level: str
    type: str
    status: str
    capacity: int  # bytes
    usage: int  # bytes
    raid_groups: tuple[RaidGroup, ...]
    initializing_status: str
    scrubbing_status: str
    active_raid_group_id: str = ""
    scrubbing_progress: int = 0
    scrubbing_scheduled: bool = False
    scrubbing_last_result: str = ""
    scrubbing_last_run: datetime | None = None
    scrubbing_next_run: datetime | None = None
    bad_blocks_severity: str = ""

    @property
    def key(self) -> str:
        """Stable identity: the pool id, its number only on firmware that omits it.

        `number` defaults to 0 when the field is missing, which would collide
        across pools, so it is the fallback, never the identity.
        """
        return self.id or str(self.number)

    @property
    def raid_level(self) -> str:
        if self.raid_groups:
            return self.raid_groups[0].current_level
        return self.prefer_level

    @property
    def available(self) -> int:
        return max(self.capacity - self.usage, 0)

    @property
    def usage_percent(self) -> float:
        return round(self.usage / self.capacity * 100, 1) if self.capacity else 0.0

    @property
    def is_healthy(self) -> bool:
        return self.status == "fullyOperational"

    @property
    def operation_progress(self) -> int | None:
        """Percent done of the operation the pool is running, else None.

        The console reports one progress per pool: the scrub's while scrubbing,
        otherwise the active RAID group's while it syncs, rebuilds, expands or
        is repaired. Outside those states the field is a stale 0, so it is None.
        """
        if self.status in _POOL_SCRUBBING:
            return self.scrubbing_progress
        if self.status in _POOL_RAID_OPERATIONS:
            group = next(
                (g for g in self.raid_groups if g.id == self.active_raid_group_id),
                self.raid_groups[0] if self.raid_groups else None,
            )
            return group.progress if group is not None else None
        return None

    @property
    def is_at_risk(self) -> bool:
        """The console flags the pool at risk or reports bad blocks on its array.

        The vendor's remedy is a data scrub; a file-system issue is separate
        (`has_filesystem_issue`).
        """
        return self.status in _POOL_AT_RISK or bool(self.bad_blocks_severity)

    @property
    def has_filesystem_issue(self) -> bool:
        """The console detected file-system errors on the pool."""
        return self.status == _POOL_FILESYSTEM_ISSUE

    @property
    def has_problem(self) -> bool:
        """The pool needs attention: anything but healthy or a routine scrub.

        A scrub is maintenance and leaves redundancy intact, so it is not a
        problem. A RAID operation (sync, rebuild, expansion, repair) is: the
        array runs with reduced redundancy until it finishes. Bad blocks count
        even while the status still reads healthy.
        """
        healthy = self.status == "fullyOperational" or self.status in _POOL_SCRUBBING
        return not healthy or self.is_at_risk

    @classmethod
    def from_api(cls, d: dict[str, Any]) -> Pool:
        groups = tuple(RaidGroup.from_api(g) for g in d.get("raidGroups") or [])
        scrub = d.get("dataScrubbing") or {}
        schedule = scrub.get("schedule") or {}
        last_run = scrub.get("lastTaskRun") or {}
        bad_blocks = d.get("raidBadBlocks") or {}
        return cls(
            number=_i0(d.get("number")),
            id=_s(d.get("id")),
            prefer_level=_s(d.get("preferLevel")),
            type=_s(d.get("type")),
            status=_s(d.get("status")),
            capacity=_i0(d.get("capacity")),
            usage=_i0(d.get("usage")),
            raid_groups=groups,
            initializing_status=_s(d.get("initializingStatus")),
            scrubbing_status=_s(scrub.get("status")),
            active_raid_group_id=_s(d.get("activeRaidGroupId")),
            scrubbing_progress=_i0(scrub.get("progress")),
            scrubbing_scheduled=_b(schedule.get("enabled")),
            scrubbing_last_result=_s(last_run.get("status")),
            scrubbing_last_run=_when(last_run.get("finishedAt")),
            scrubbing_next_run=_when(scrub.get("nextRun")),
            bad_blocks_severity=_s(bad_blocks.get("severity")),
        )


@dataclass(frozen=True, slots=True)
class Storage:
    """The full storage snapshot: pools + disks + cache slots."""

    pools: tuple[Pool, ...]
    disks: tuple[Disk, ...]
    cache_slot_count: int

    @property
    def total_capacity(self) -> int:
        return sum(p.capacity for p in self.pools)

    @property
    def total_usage(self) -> int:
        return sum(p.usage for p in self.pools)

    @property
    def total_available(self) -> int:
        return max(self.total_capacity - self.total_usage, 0)

    @property
    def usage_percent(self) -> float:
        cap = self.total_capacity
        return round(self.total_usage / cap * 100, 1) if cap else 0.0

    @property
    def at_risk_disk_count(self) -> int:
        return sum(1 for d in self.disks if d.is_at_risk)

    @property
    def average_disk_temperature(self) -> float | None:
        temps = [d.temperature for d in self.disks if d.is_present and d.temperature is not None]
        return round(sum(temps) / len(temps), 1) if temps else None

    def disks_for_pool(self, pool_id: str) -> tuple[Disk, ...]:
        return tuple(d for d in self.disks if d.pool_id == pool_id)

    @classmethod
    def from_api(cls, d: dict[str, Any]) -> Storage:
        pools = tuple(Pool.from_api(p) for p in d.get("pools") or [])
        disks = tuple(Disk.from_api(x) for x in d.get("disks") or [])
        cache = d.get("cacheSlots") or []
        return cls(pools=pools, disks=disks, cache_slot_count=len(cache))


@dataclass(frozen=True, slots=True)
class NetworkInterface:
    """A physical network interface reported by device-info."""

    name: str
    connected: bool
    link_speed: str
    max_speed: str

    @classmethod
    def from_api(cls, d: dict[str, Any]) -> NetworkInterface:
        return cls(
            name=_s(d.get("interfaceName")),
            connected=_b(d.get("connected")),
            link_speed=_s(d.get("linkSpeed")),
            max_speed=_s(d.get("maxSpeed")),
        )


@dataclass(frozen=True, slots=True)
class DeviceInfo:
    """System telemetry from the Drive device-info endpoint."""

    name: str
    model: str
    version: str  # Drive app version
    firmware_version: str  # UniFi OS version
    status: str
    cpu_load: float  # fraction 0..1
    cpu_temperature: float | None  # °C
    memory_total_kb: int
    memory_free_kb: int
    memory_available_kb: int
    startup_time: datetime | None
    network_interfaces: tuple[NetworkInterface, ...]

    @property
    def cpu_percent(self) -> float:
        return round(self.cpu_load * 100, 1)

    @property
    def memory_used_kb(self) -> int:
        return max(self.memory_total_kb - self.memory_available_kb, 0)

    @property
    def memory_percent(self) -> float:
        total = self.memory_total_kb
        return round(self.memory_used_kb / total * 100, 1) if total else 0.0

    @property
    def primary_interface(self) -> NetworkInterface | None:
        connected = next((n for n in self.network_interfaces if n.connected), None)
        if connected:
            return connected
        return self.network_interfaces[0] if self.network_interfaces else None

    @property
    def link_speed(self) -> str | None:
        nic = self.primary_interface
        return (nic.link_speed or None) if nic else None

    @classmethod
    def from_api(cls, d: dict[str, Any]) -> DeviceInfo:
        cpu = d.get("cpu") or {}
        mem = d.get("memory") or {}
        temp = cpu.get("temperature")
        return cls(
            name=_s(d.get("name")),
            model=_s(d.get("model")),
            version=_s(d.get("version")),
            firmware_version=_s(d.get("firmwareVersion")),
            status=_s(d.get("status")),
            cpu_load=_f(cpu.get("currentload")),
            cpu_temperature=_f(temp) if temp is not None else None,
            memory_total_kb=_i0(mem.get("total")),
            memory_free_kb=_i0(mem.get("free")),
            memory_available_kb=_i0(mem.get("available")),
            startup_time=_dt(d.get("startupTime")),
            network_interfaces=tuple(
                NetworkInterface.from_api(n) for n in d.get("networkInterfaces") or []
            ),
        )


@dataclass(frozen=True, slots=True)
class NetworkIO:
    """Instantaneous network throughput."""

    rx_kbps: float
    tx_kbps: float
    timestamp: str

    @classmethod
    def from_api(cls, d: dict[str, Any]) -> NetworkIO:
        return cls(
            rx_kbps=_f(d.get("receiveKBPS")),
            tx_kbps=_f(d.get("transmitKBPS")),
            timestamp=_s(d.get("timestamp")),
        )


def _last_rate(series: Any) -> float | None:
    """The newest sample of a rate series, or None when there is none."""
    if not isinstance(series, list) or not series:
        return None
    value = series[-1]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


@dataclass(frozen=True, slots=True)
class StorageIO:
    """Disk throughput of the whole system over the latest completed bucket.

    The console reports one system-wide series, not one per pool. Its
    ``readIOPS``/``writeIOPS`` series are null in every sample (UniFi OS 5.1.33,
    Drive 4.4.17), so they are not modelled.
    """

    read_kbps: float | None
    write_kbps: float | None
    window_end: int | None
    """Unix time the reported bucket ends at; the next one completes an interval later."""
    interval: int | None

    @classmethod
    def from_api(cls, d: dict[str, Any]) -> StorageIO:
        data = d.get("data")
        data = data if isinstance(data, dict) else {}
        series = data.get("series")
        series = series if isinstance(series, dict) else {}
        window = data.get("window")
        window = window if isinstance(window, dict) else {}
        return cls(
            read_kbps=_last_rate(series.get("readKBPS")),
            write_kbps=_last_rate(series.get("writeKBPS")),
            window_end=_i(window.get("end")),
            interval=_i(window.get("interval")),
        )


@dataclass(frozen=True, slots=True)
class Share:
    """A shared drive (SMB/NFS share)."""

    id: str
    name: str
    type: str
    status: str
    storage_pool_id: str
    quota_bytes: int | None  # None == unlimited; the console reports decimal GB
    usage: int
    member_count: int
    snapshot_enabled: bool
    encryption_status: str
    remote_backup_enabled: bool

    @classmethod
    def from_api(cls, d: dict[str, Any]) -> Share:
        prot = d.get("protections") or {}
        quota = _i(d.get("quota"))
        return cls(
            id=_s(d.get("id")),
            name=_s(d.get("name")),
            type=_s(d.get("type")),
            status=_s(d.get("status")),
            storage_pool_id=_s(d.get("storagePoolId")),
            quota_bytes=None if quota is None or quota < 0 else quota * _BYTES_PER_QUOTA_UNIT,
            usage=_i0(d.get("usage")),
            member_count=_i0(d.get("memberCount")),
            snapshot_enabled=_b(prot.get("snapshotEnabled")),
            encryption_status=_s(prot.get("encryptionStatus")),
            remote_backup_enabled=_b(prot.get("remoteBackupEnabled")),
        )


@dataclass(frozen=True, slots=True)
class SystemIdentity:
    """Public device identity from the short /api/system payload."""

    mac: str
    name: str
    model_shortname: str
    device_state: str

    @classmethod
    def from_api(cls, d: dict[str, Any]) -> SystemIdentity:
        hw = d.get("hardware") or {}
        return cls(
            mac=_s(d.get("mac")),
            name=_s(d.get("name")),
            model_shortname=_s(hw.get("shortname")),
            device_state=_s(d.get("deviceState")),
        )


@dataclass(frozen=True, slots=True)
class Application:
    """An installed UniFi OS application/integration (name + version)."""

    name: str
    version: str

    @classmethod
    def from_api(cls, d: dict[str, Any]) -> Application:
        return cls(name=_s(d.get("name")), version=_s(d.get("version")))


@dataclass(frozen=True, slots=True)
class UpdateInfo:
    """Firmware / app update availability from the full /api/system payload.

    The full payload is returned to session auth; an API key gets a short payload
    with no firmware/apps data, so the ``*_latest`` fields come back None. The
    ``*_channel`` fields name the release channel the offered version comes from
    (``release``, ``release-candidate``, ...).
    """

    unifi_os_installed: str
    unifi_os_latest: str | None
    drive_installed: str
    drive_latest: str | None
    applications: tuple[Application, ...]
    unifi_os_channel: str | None = None
    drive_channel: str | None = None

    @property
    def has_data(self) -> bool:
        """True when the full (session) payload was parsed."""
        return bool(self.unifi_os_latest or self.drive_installed)

    @classmethod
    def from_api(cls, d: dict[str, Any]) -> UpdateInfo:
        fw = d.get("firmware") or {}
        latest = fw.get("latest") or {}
        hw = d.get("hardware") or {}
        apps = d.get("apps") or {}
        controllers = apps.get("controllers") or []
        drive = next(
            (c for c in controllers if isinstance(c, dict) and c.get("name") == "drive"),
            {},
        )
        avail = drive.get("updateAvailable")
        installed = [
            a
            for a in (list(controllers) + list(apps.get("apps") or []))
            if isinstance(a, dict) and a.get("name")
        ]
        # Installed UniFi OS is under hardware.firmwareVersion (top-level
        # firmwareVersion is empty on real hardware). Normalize both sides so
        # "5.1.19" and "v5.1.19+3fbc1da" don't read as an available update.
        os_installed = _norm_version(hw.get("firmwareVersion") or d.get("firmwareVersion"))
        drive_installed = _s(drive.get("version"))
        return cls(
            unifi_os_installed=os_installed,
            unifi_os_latest=_not_older(_norm_version(latest.get("version")), os_installed),
            drive_installed=drive_installed,
            drive_latest=(
                _not_older(_norm_version(avail), _norm_version(drive_installed))
                if isinstance(avail, str)
                else None
            ),
            applications=tuple(Application.from_api(a) for a in installed),
            unifi_os_channel=_channel(latest.get("channel") or fw.get("releaseChannel")),
            drive_channel=_channel(drive.get("releaseChannel")),
        )


@dataclass(frozen=True, slots=True)
class FanControl:
    """Fan profile state from the Drive fan-control endpoint."""

    current_profile: str
    available_profiles: tuple[str, ...]

    @classmethod
    def from_api(cls, d: dict[str, Any]) -> FanControl:
        return cls(
            current_profile=_s(d.get("currentProfile")),
            available_profiles=tuple(str(p) for p in (d.get("availableProfiles") or [])),
        )


@dataclass(frozen=True, slots=True)
class ConsoleBackup:
    """The console's own auto-backup configuration, from the full /api/system.

    Configuration only: whether the console backs itself up and how often. When
    the last backup ran is behind a permission the integration does not ask for.
    ``frequency`` is lower-cased (``daily``, ``weekly``, ``monthly``); a payload
    without the field leaves the matching value None.
    """

    enabled: bool | None
    frequency: str | None

    @property
    def has_data(self) -> bool:
        """True when the full (session) payload carried the backup settings."""
        return self.enabled is not None or self.frequency is not None

    @classmethod
    def from_api(cls, d: dict[str, Any]) -> ConsoleBackup:
        enabled = d.get("autoBackupEnabled")
        schedule = d.get("backupSchedule")
        frequency = schedule.get("frequency") if isinstance(schedule, dict) else None
        return cls(
            enabled=enabled if isinstance(enabled, bool) else None,
            frequency=frequency.lower() if isinstance(frequency, str) and frequency else None,
        )


@dataclass(frozen=True, slots=True)
class SystemReadings:
    """Everything read from one full /api/system payload.

    The payload is fetched once and every reading derived from it, so adding a
    reading does not add a request.
    """

    update_info: UpdateInfo
    console_backup: ConsoleBackup

    @classmethod
    def from_api(cls, d: dict[str, Any]) -> SystemReadings:
        return cls(update_info=UpdateInfo.from_api(d), console_backup=ConsoleBackup.from_api(d))


@dataclass(frozen=True, slots=True)
class NotificationSummary:
    """Privacy-safe summary of recent notifications: counts and latest time only.

    The notification bodies (event_data / cef_log) are PII and are never retained.
    """

    total: int
    by_category: tuple[tuple[str, int], ...]
    latest: datetime | None

    @classmethod
    def from_api(cls, data: Any) -> NotificationSummary:
        if isinstance(data, list):
            rows: Any = data
        elif isinstance(data, dict):
            rows = data.get("data") or data.get("notifications") or []
        else:
            rows = []  # null / unexpected shape -> empty summary (fail closed)
        items = [i for i in rows if isinstance(i, dict)]
        counts: dict[str, int] = {}
        latest: datetime | None = None
        for i in items:
            cat = _s(i.get("category")) or "other"
            counts[cat] = counts.get(cat, 0) + 1
            ts = _dt(i.get("created_at") or i.get("createdAt"))
            if ts is not None and (latest is None or ts > latest):
                latest = ts
        return cls(total=len(items), by_category=tuple(sorted(counts.items())), latest=latest)


@dataclass(frozen=True, slots=True)
class LogSummary:
    """Privacy-safe summary of recent log entries: count and latest time only.

    Log bodies (the ``data`` field) are PII and are never retained.
    """

    total: int
    latest: datetime | None

    @classmethod
    def from_api(cls, data: Any) -> LogSummary:
        if isinstance(data, dict):
            rows: Any = data.get("logs") or []
        elif isinstance(data, list):
            rows = data
        else:
            rows = []  # null / unexpected shape -> empty summary (fail closed)
        logs = [x for x in rows if isinstance(x, dict)]
        latest: datetime | None = None
        for x in logs:
            ts = _dt(x.get("createdAt") or x.get("created_at"))
            if ts is not None and (latest is None or ts > latest):
                latest = ts
        return cls(total=len(logs), latest=latest)
