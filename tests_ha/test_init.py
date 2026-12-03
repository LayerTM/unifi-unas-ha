"""Setup, unload, and coordinator-failure tests."""

from __future__ import annotations

import inspect
import logging
from dataclasses import replace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest
import yarl
from custom_components import unifi_unas_rest as integration
from custom_components.unifi_unas_rest import async_remove_config_entry_device, entity
from custom_components.unifi_unas_rest.aiounas import (
    ApiKeyAuth,
    Capabilities,
    UnasApiError,
    UnasAuthError,
    UnasClient,
    UnasConnectionError,
)
from custom_components.unifi_unas_rest.const import DOMAIN
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import label_registry as lr
from multidict import CIMultiDict
from pytest_homeassistant.common import MockConfigEntry


def _device(hass: HomeAssistant, entry: MockConfigEntry, ident: str) -> dr.DeviceEntry | None:
    """Find one of this entry's devices by identifier.

    Not `async_get_device`: that is deprecated in HA 2026.9 because identifiers
    are no longer unique across config entries, and its replacement does not
    exist on the older cores this integration still supports.
    """
    return next(
        (
            device
            for device in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
            if (DOMAIN, ident) in device.identifiers
        ),
        None,
    )


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_setup_creates_entities(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    assert config_entry.state is ConfigEntryState.LOADED

    registry = er.async_get(hass)
    entries = er.async_entries_for_config_entry(registry, config_entry.entry_id)
    # 16 aggregate + 2x5 disk + 1x5 pool sensors + connectivity + storage_problem
    # + 2x disk_problem
    assert len(entries) >= 30

    def state_of(platform: str, key: str) -> str | None:
        eid = registry.async_get_entity_id(platform, DOMAIN, f"AABBCC000001_{key}")
        assert eid, key
        return hass.states.get(eid).state

    assert state_of("sensor", "storage_usage") == "37.1"
    assert state_of("sensor", "cpu_temperature") == "66.3"
    assert state_of("sensor", "raid_level") == "raid1"
    assert state_of("sensor", "disk1_temperature") == "47"
    assert state_of("binary_sensor", "disk1_problem") == "off"
    assert state_of("binary_sensor", "storage_problem") == "off"
    assert state_of("binary_sensor", "device_online") == "on"


async def test_per_pool_sensors(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    registry = er.async_get(hass)
    # Pool sub-devices are keyed on the stable pool id (from the fixture).
    pool = "00000000-0000-4000-8000-000000000001"

    def state_of(key: str) -> str | None:
        eid = registry.async_get_entity_id("sensor", DOMAIN, f"AABBCC000001_pool{pool}_{key}")
        assert eid, key
        return hass.states.get(eid).state

    assert state_of("raid_level") == "raid1"
    assert state_of("status") == "fullyOperational"
    assert state_of("usage") == "37.1"
    # capacity + used exist as their own entities too
    assert registry.async_get_entity_id("sensor", DOMAIN, f"AABBCC000001_pool{pool}_capacity")
    assert registry.async_get_entity_id("sensor", DOMAIN, f"AABBCC000001_pool{pool}_used")


async def test_disk_io_and_scrub_sensors(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    registry = er.async_get(hass)
    pool = "00000000-0000-4000-8000-000000000001"

    def state(key: str) -> str | None:
        eid = registry.async_get_entity_id("sensor", DOMAIN, f"AABBCC000001_{key}")
        assert eid, key
        return hass.states.get(eid).state

    # Disk I/O rate sensors are high-churn -> registered but disabled by default.
    for key in ("disk1_read_rate", "disk1_write_rate"):
        eid = registry.async_get_entity_id("sensor", DOMAIN, f"AABBCC000001_{key}")
        assert eid, key
        assert registry.async_get(eid).disabled_by is not None
    assert state(f"pool{pool}_scrubbing") == "idle"


async def test_link_speed_and_last_boot(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    registry = er.async_get(hass)

    def state(key: str) -> str | None:
        eid = registry.async_get_entity_id("sensor", DOMAIN, f"AABBCC000001_{key}")
        assert eid, key
        return hass.states.get(eid).state

    assert state("link_speed") == "2.5 GbE"
    assert state("last_boot").startswith("2026-06-18")  # from fixture startupTime


async def test_user_count_sensor(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    registry = er.async_get(hass)
    eid = registry.async_get_entity_id("sensor", DOMAIN, "AABBCC000001_user_count")
    assert eid
    assert hass.states.get(eid).state == "6"


async def test_applications_and_event_sensors(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    registry = er.async_get(hass)

    def entity(key: str):
        eid = registry.async_get_entity_id("sensor", DOMAIN, f"AABBCC000001_{key}")
        assert eid, key
        return hass.states.get(eid)

    apps = entity("applications")
    assert apps.state == "2"
    assert apps.attributes["drive"] == "4.3.6"
    assert apps.attributes["users"] == "1.13.6"

    events = entity("recent_events")
    assert events.state == "4"
    assert events.attributes["backups"] == 2
    assert events.attributes["admins"] == 1

    assert entity("last_event").state.startswith("2026-07-02")
    assert entity("log_entries").state == "2"


async def test_supplementary_sensors_absent_without_capability(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    # When the probe reports no notifications/logs scope, those sensors are not created.
    caps = Capabilities(
        storage=True,
        device_info=True,
        network_io=True,
        shares=True,
        users=True,
        updates=True,
        notifications=False,
        logs=False,
        storage_io=False,
    )
    with patch("custom_components.unifi_unas_rest.probe", AsyncMock(return_value=caps)):
        await _setup(hass, config_entry)

    registry = er.async_get(hass)
    assert registry.async_get_entity_id("sensor", DOMAIN, "AABBCC000001_recent_events") is None
    assert registry.async_get_entity_id("sensor", DOMAIN, "AABBCC000001_last_event") is None
    assert registry.async_get_entity_id("sensor", DOMAIN, "AABBCC000001_log_entries") is None
    # applications is gated on the (still-present) updates capability
    assert registry.async_get_entity_id("sensor", DOMAIN, "AABBCC000001_applications")


async def test_per_share_entities(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    registry = er.async_get(hass)
    s1 = "00000000-0000-4000-8000-000000000011"  # Share1 in the fixture

    def sensor(key: str) -> str | None:
        eid = registry.async_get_entity_id("sensor", DOMAIN, f"AABBCC000001_share{s1}_{key}")
        assert eid, key
        return hass.states.get(eid).state

    def binary(key: str) -> str | None:
        eid = registry.async_get_entity_id("binary_sensor", DOMAIN, f"AABBCC000001_share{s1}_{key}")
        assert eid, key
        return hass.states.get(eid).state

    assert sensor("members") == "4"
    assert sensor("encryption") == "unencrypted"
    assert binary("snapshot") == "on"  # Share1 has snapshots enabled
    assert binary("backup") == "off"
    # usage + quota entities exist (quota is unlimited -> unknown state, still an entity)
    assert registry.async_get_entity_id("sensor", DOMAIN, f"AABBCC000001_share{s1}_usage")
    assert registry.async_get_entity_id("sensor", DOMAIN, f"AABBCC000001_share{s1}_quota")


async def test_update_entities(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    registry = er.async_get(hass)
    eid = registry.async_get_entity_id("update", DOMAIN, "AABBCC000001_unifi_os_update")
    assert eid
    st = hass.states.get(eid)
    assert st.attributes["installed_version"] == "5.1.19"
    assert st.attributes["latest_version"] == "5.2.0"
    assert st.state == "on"  # update available (installed != latest)
    assert registry.async_get_entity_id("update", DOMAIN, "AABBCC000001_drive_update")


async def test_capability_error_degrades_gracefully(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    from custom_components.unifi_unas_rest.aiounas import UnasCapabilityError

    # A transient scope denial on a supplementary fetch must NOT fail the update.
    mock_aiounas.get_user_count = AsyncMock(side_effect=UnasCapabilityError("forbidden"))
    await _setup(hass, config_entry)
    assert config_entry.state is ConfigEntryState.LOADED

    registry = er.async_get(hass)
    # core sensors keep working; only the account-count degraded
    assert registry.async_get_entity_id("sensor", DOMAIN, "AABBCC000001_storage_usage")


async def test_no_update_entities_without_capability(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    caps = Capabilities(
        storage=True,
        device_info=True,
        network_io=True,
        shares=True,
        users=True,
        updates=False,
        notifications=True,
        logs=True,
        storage_io=True,
    )
    with patch("custom_components.unifi_unas_rest.probe", AsyncMock(return_value=caps)):
        await _setup(hass, config_entry)
    registry = er.async_get(hass)
    assert registry.async_get_entity_id("update", DOMAIN, "AABBCC000001_unifi_os_update") is None


async def test_coordinator_auth_error_sets_setup_error(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    # An auth error during the coordinator's data fetch -> ConfigEntryAuthFailed.
    mock_aiounas.get_storage = AsyncMock(side_effect=UnasAuthError("expired"))
    config_entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.SETUP_ERROR


async def test_coordinator_connection_error_retries(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    # A connection error during the fetch -> UpdateFailed -> setup retry.
    mock_aiounas.get_storage = AsyncMock(side_effect=UnasConnectionError("down"))
    config_entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_high_churn_sensors_disabled_by_default(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    registry = er.async_get(hass)
    for key in ("network_rx", "network_tx"):
        eid = registry.async_get_entity_id("sensor", DOMAIN, f"AABBCC000001_{key}")
        assert eid, key
        assert registry.async_get(eid).disabled_by is not None


async def test_stale_sub_device_is_removable(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    dev_reg = dr.async_get(hass)
    eid = config_entry.entry_id

    hub = _device(hass, config_entry, eid)
    disk1 = _device(hass, config_entry, f"{eid}_disk1")
    assert hub and disk1
    # Present devices are kept; a vanished one can be removed.
    assert await async_remove_config_entry_device(hass, config_entry, hub) is False
    assert await async_remove_config_entry_device(hass, config_entry, disk1) is False

    ghost = dev_reg.async_get_or_create(
        config_entry_id=eid, identifiers={(DOMAIN, f"{eid}_disk99")}
    )
    assert await async_remove_config_entry_device(hass, config_entry, ghost) is True


async def test_dynamic_disk_added_at_runtime(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    registry = er.async_get(hass)
    assert registry.async_get_entity_id("sensor", DOMAIN, "AABBCC000001_disk3_temperature") is None

    coordinator = config_entry.runtime_data.coordinator
    data = coordinator.data
    new_disk = replace(data.storage.disks[0], slot="3")
    new_storage = replace(data.storage, disks=(*data.storage.disks, new_disk))
    coordinator.async_set_updated_data(replace(data, storage=new_storage))
    await hass.async_block_till_done()

    # A disk that appears between polls gets its entities without a reload.
    assert registry.async_get_entity_id("sensor", DOMAIN, "AABBCC000001_disk3_temperature")
    assert registry.async_get_entity_id("binary_sensor", DOMAIN, "AABBCC000001_disk3_problem")


async def test_unload(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    assert await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.NOT_LOADED


@pytest.mark.parametrize("platforms_unloaded", [True, False])
async def test_unload_on_a_core_that_takes_a_boolean(
    hass: HomeAssistant,
    mock_aiounas: AsyncMock,
    config_entry: MockConfigEntry,
    platforms_unloaded: bool,
) -> None:
    """Before 2026.11 core takes a boolean from the entry methods.

    The minimum-version job runs that contract for real; this measures the branch
    where coverage is measured, by asking the module for the older contract.
    """
    await _setup(hass, config_entry)
    clear = MagicMock()
    with (
        patch.object(integration, "_RESULT_IS_NONE", False),
        patch.object(integration, "clear_storage_issues", clear),
        patch.object(
            hass.config_entries,
            "async_unload_platforms",
            AsyncMock(return_value=platforms_unloaded),
        ),
    ):
        assert integration._succeeded() is True
        assert await integration.async_unload_entry(hass, config_entry) is platforms_unloaded
    # The drive-risk repairs are withdrawn only when the entry really unloaded.
    assert clear.called is platforms_unloaded


async def test_failed_unload_is_raised_and_keeps_the_repairs(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    """On a core that raises a failed unload, the failure propagates with its reason."""
    await _setup(hass, config_entry)
    clear = MagicMock()
    with (
        patch.object(integration, "_RESULT_IS_NONE", True),
        patch.object(integration, "clear_storage_issues", clear),
        patch.object(
            hass.config_entries,
            "async_unload_platforms_or_raise",
            AsyncMock(side_effect=ConfigEntryError("platforms did not unload")),
            create=True,
        ),
        pytest.raises(ConfigEntryError),
    ):
        await integration.async_unload_entry(hass, config_entry)
    clear.assert_not_called()


async def test_auth_failure_sets_error(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    mock_aiounas.async_prepare = AsyncMock(side_effect=UnasAuthError("bad"))
    config_entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.SETUP_ERROR


async def test_connection_error_retries(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    mock_aiounas.async_prepare = AsyncMock(side_effect=UnasConnectionError("down"))
    config_entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.SETUP_RETRY


@pytest.mark.parametrize(
    "message",
    [
        "non-JSON response for /proxy/drive/api/v2/storage: the console served its web UI",
        "console redirected /proxy/drive/api/v2/storage to its web UI",
    ],
)
async def test_booting_console_retries_setup_then_loads(
    hass: HomeAssistant,
    mock_aiounas: AsyncMock,
    config_entry: MockConfigEntry,
    message: str,
) -> None:
    """A console still booting answers with its web UI; setup must retry, not fail.

    The probe's first read raises UnasApiError for both shapes of that answer (a
    non-JSON 200 and a redirect). That used to escape async_setup_entry as
    SETUP_ERROR, which Home Assistant never retries, so a reboot of the console
    left the entry dead until the user reloaded it by hand.
    """
    caps = await integration.probe(mock_aiounas)  # the fixture's patched probe
    probe = AsyncMock(side_effect=[UnasApiError(message), caps])
    with patch("custom_components.unifi_unas_rest.probe", probe):
        config_entry.add_to_hass(hass)
        assert not await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()
        assert config_entry.state is ConfigEntryState.SETUP_RETRY

        # The console is up on the next attempt.
        await hass.config_entries.async_reload(config_entry.entry_id)
        await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.LOADED


class _UiResponse:
    """Response serving the UniFi OS UI shell instead of JSON."""

    def __init__(self, status: int) -> None:
        self.status = status
        self.headers: dict[str, str] = {}

    async def __aenter__(self) -> _UiResponse:
        return self

    async def __aexit__(self, *exc: object) -> bool:
        return False

    async def json(self) -> object:
        info = aiohttp.RequestInfo(yarl.URL("https://192.0.2.10/x"), "GET", CIMultiDict(), None)
        raise aiohttp.ContentTypeError(info, (), message="text/html")

    async def read(self) -> bytes:
        return b"<!doctype html><html><head><title>UniFi OS</title></head></html>"


class _UiSession:
    """Session whose console answers every path with its web UI (or a status)."""

    def __init__(self, status: int = 200) -> None:
        self._status = status

    def request(self, method: str, url: str, **kwargs: object) -> _UiResponse:
        return _UiResponse(self._status)


async def test_console_serving_ui_does_not_trigger_reauth(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    """A console answering an API path with its web UI must not detach the entry.

    End-to-end through the real transport, because the defect lived there: it
    classified a 2xx-non-JSON body as an auth failure, and the coordinator turns
    an auth failure into ConfigEntryAuthFailed -- terminal in Home Assistant. One
    such response during a firmware update permanently detached the entry while
    the credential was still valid. The console is merely unavailable, so this has
    to surface as UpdateFailed and be retried.
    """
    await _setup(hass, config_entry)
    assert config_entry.state is ConfigEntryState.LOADED

    coordinator = config_entry.runtime_data.coordinator
    coordinator.client = UnasClient(
        _UiSession(),  # type: ignore[arg-type]
        "192.0.2.10",
        ApiKeyAuth("still-valid-key"),
        ssl=False,
    )
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert coordinator.last_update_success is False
    assert config_entry.state is ConfigEntryState.LOADED
    assert not [
        flow
        for flow in hass.config_entries.flow.async_progress()
        if flow["context"].get("source") == "reauth"
    ]


async def test_real_401_still_triggers_reauth(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    """The other half of the contract: a rejected credential must still reauth."""
    await _setup(hass, config_entry)

    coordinator = config_entry.runtime_data.coordinator
    coordinator.client = UnasClient(
        _UiSession(status=401),  # type: ignore[arg-type]
        "192.0.2.10",
        ApiKeyAuth("revoked-key"),
        ssl=False,
    )
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert [
        flow
        for flow in hass.config_entries.flow.async_progress()
        if flow["context"].get("source") == "reauth"
    ]


def test_via_device_id_feature_check_matches_the_device_registry() -> None:
    """The check on `DeviceInfo` agrees with what the registry itself accepts.

    Run on the oldest and the newest supported core: where the registry takes
    `via_device_id` the hub link must use it, where it does not it must not.
    """
    accepted = (
        "via_device_id" in inspect.signature(dr.DeviceRegistry.async_get_or_create).parameters
    )
    assert entity._ACCEPTS_VIA_DEVICE_ID is accepted


async def test_subdevices_link_to_hub_without_deprecated_api(
    hass: HomeAssistant,
    mock_aiounas: AsyncMock,
    config_entry: MockConfigEntry,
) -> None:
    """Every disk / pool / share sub-device hangs off the hub by device-registry id.

    `via_device` (an identifiers tuple) is deprecated in favour of `via_device_id`
    and is removed in Home Assistant 2027.8. That core says nothing about it is
    asserted for every test at once by the `ha_deprecation_log` guard; what is
    left here is the behaviour itself — the sub-devices really do hang off the hub.
    """
    await _setup(hass, config_entry)
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), config_entry.entry_id)
    hub = next(d for d in devices if (DOMAIN, config_entry.entry_id) in d.identifiers)
    children = [device for device in devices if device.id != hub.id]
    assert children, "expected disk / pool / share sub-devices"
    assert all(device.via_device_id == hub.id for device in children)


async def test_supplementary_auth_error_does_not_detach_the_entry(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    """A 401 on one session-only read must not send a good key into re-auth.

    Reported against UniFi OS 5.1.33 / Drive 4.4.9, which answers an API key on
    /api/notifications with 401 where earlier firmware answered 403. Treating it
    as a credential failure made setup fail, Home Assistant ask for the key
    again, the flow validate it successfully against a read the key can reach,
    and setup fail again on the same endpoint — a loop with no exit.
    """
    mock_aiounas.get_notification_summary = AsyncMock(
        side_effect=UnasAuthError("unauthorized for /api/notifications")
    )
    await _setup(hass, config_entry)

    assert config_entry.state is ConfigEntryState.LOADED
    registry = er.async_get(hass)
    # Core telemetry is untouched; the refused read simply carries no value.
    assert hass.states.get(
        registry.async_get_entity_id("sensor", DOMAIN, "AABBCC000001_storage_usage")
    ).state not in ("unknown", "unavailable")
    assert hass.states.get(
        registry.async_get_entity_id("sensor", DOMAIN, "AABBCC000001_recent_events")
    ).state in ("unknown", "unavailable")


async def test_api_key_out_of_scope_reads_are_named_in_the_log(
    hass: HomeAssistant,
    mock_aiounas: AsyncMock,
    config_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Otherwise the only symptom is entities that silently never appear."""
    caps = Capabilities(
        storage=True,
        device_info=True,
        network_io=True,
        shares=False,
        users=False,
        updates=False,
        notifications=False,
        logs=False,
        storage_io=False,
    )
    with (
        caplog.at_level(logging.INFO, logger="custom_components.unifi_unas_rest"),
        patch("custom_components.unifi_unas_rest.probe", AsyncMock(return_value=caps)),
    ):
        await _setup(hass, config_entry)

    assert "not authorized for" in caplog.text
    assert "notifications" in caplog.text

    # And the readings themselves create nothing — not a permanently
    # unavailable row, which reads as a fault rather than as a scope.
    registry = er.async_get(hass)
    assert registry.async_get_entity_id("sensor", DOMAIN, "AABBCC000001_recent_events") is None
    assert registry.async_get_entity_id("sensor", DOMAIN, "AABBCC000001_user_count") is None
    # Core telemetry is unaffected.
    assert registry.async_get_entity_id("sensor", DOMAIN, "AABBCC000001_storage_usage")


async def test_nothing_logged_when_every_read_is_in_scope(
    hass: HomeAssistant,
    mock_aiounas: AsyncMock,
    config_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The other branch — a line that fires on a healthy entry gets ignored."""
    with caplog.at_level(logging.INFO, logger="custom_components.unifi_unas_rest"):
        await _setup(hass, config_entry)

    assert "not authorized for" not in caplog.text


async def _all_caps(**overrides: bool) -> Capabilities:
    """Every reading in scope, minus the ones a test names."""
    base = dict(
        storage=True,
        device_info=True,
        network_io=True,
        shares=True,
        users=True,
        updates=True,
        notifications=True,
        logs=True,
        storage_io=True,
        backup_tasks=True,
        console_backup=True,
    )
    return Capabilities(**{**base, **overrides})


async def test_narrowing_the_auth_removes_the_readings_it_lost(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    """Entities of a reading that left scope must go, not linger unavailable.

    This is what a reconfigure from a local account to an API key does: the
    console stops serving shares, accounts, updates, notifications and logs, so
    the platforms create nothing for them — while everything created under the
    wider authentication stayed in the registry, permanently `unavailable`. On
    a real entry that was 61 of 103 rows, every one of them reading as a fault.
    """
    # First run: a local account, everything in scope.
    await _setup(hass, config_entry)
    registry = er.async_get(hass)
    wide = {e.unique_id for e in er.async_entries_for_config_entry(registry, config_entry.entry_id)}
    assert f"{config_entry.unique_id}_user_count" in wide
    assert any(uid.startswith(f"{config_entry.unique_id}_share") for uid in wide)
    assert f"{config_entry.unique_id}_recent_events" in wide
    assert f"{config_entry.unique_id}_log_entries" in wide
    assert f"{config_entry.unique_id}_storage_read_rate" in wide

    # Second run: the same entry, now reaching only the core readings.
    narrow_caps = await _all_caps(
        shares=False,
        users=False,
        updates=False,
        notifications=False,
        logs=False,
        storage_io=False,
    )
    await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    with patch("custom_components.unifi_unas_rest.probe", AsyncMock(return_value=narrow_caps)):
        assert await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    narrow = {
        e.unique_id for e in er.async_entries_for_config_entry(registry, config_entry.entry_id)
    }
    assert f"{config_entry.unique_id}_user_count" not in narrow
    assert not any(uid.startswith(f"{config_entry.unique_id}_share") for uid in narrow)
    assert f"{config_entry.unique_id}_recent_events" not in narrow
    assert f"{config_entry.unique_id}_last_event" not in narrow
    assert f"{config_entry.unique_id}_log_entries" not in narrow
    assert f"{config_entry.unique_id}_storage_read_rate" not in narrow
    assert f"{config_entry.unique_id}_storage_write_rate" not in narrow
    assert f"{config_entry.unique_id}_applications" not in narrow
    # Nothing is left behind as unavailable.
    assert all(
        hass.states.get(e.entity_id) is None or hass.states.get(e.entity_id).state != "unavailable"
        for e in er.async_entries_for_config_entry(registry, config_entry.entry_id)
    )
    # The core readings are untouched — this prunes scope, not everything.
    assert f"{config_entry.unique_id}_storage_usage" in narrow
    assert any(uid.startswith(f"{config_entry.unique_id}_disk") for uid in narrow)


async def test_a_reading_in_scope_is_never_pruned(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    """The other branch: an entry that loses nothing must lose nothing."""
    await _setup(hass, config_entry)
    registry = er.async_get(hass)
    before = {
        e.unique_id for e in er.async_entries_for_config_entry(registry, config_entry.entry_id)
    }

    await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    after = {
        e.unique_id for e in er.async_entries_for_config_entry(registry, config_entry.entry_id)
    }
    assert after == before


async def test_diagnostics_name_the_readings_out_of_scope(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    """Diagnostics carry the list, so it is readable without raising log levels.

    Measured on a live instance: the whole log held zero INFO lines, so the
    startup line alone reaches nobody who has not already changed a setting.
    """
    from custom_components.unifi_unas_rest.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    caps = await _all_caps(
        shares=False,
        users=False,
        updates=False,
        notifications=False,
        logs=False,
        storage_io=False,
        backup_tasks=False,
        console_backup=False,
    )
    with patch("custom_components.unifi_unas_rest.probe", AsyncMock(return_value=caps)):
        await _setup(hass, config_entry)

    diag = await async_get_config_entry_diagnostics(hass, config_entry)
    assert diag["readings_out_of_scope"] == [
        "shares",
        "accounts",
        "firmware updates",
        "notifications",
        "logs",
        "backup tasks",
        "console backup",
        "storage throughput",
    ]
    # Every capability is reported, not a hand-picked subset.
    assert set(diag["capabilities"]) == {
        "storage",
        "device_info",
        "network_io",
        "shares",
        "users",
        "updates",
        "notifications",
        "logs",
        "storage_io",
        "backup_tasks",
        "console_backup",
    }


async def test_diagnostics_list_is_empty_when_everything_is_in_scope(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    """A report that always names something cannot mean anything."""
    from custom_components.unifi_unas_rest.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    await _setup(hass, config_entry)
    diag = await async_get_config_entry_diagnostics(hass, config_entry)
    assert diag["readings_out_of_scope"] == []


_REGENERATE_AVAILABLE = hasattr(er.EntityRegistry, "async_regenerate_entity_id")


@pytest.mark.parametrize(
    ("customization", "changes"),
    [
        ("name", {"name": "My accounts"}),
        ("icon", {"icon": "mdi:account-group"}),
        ("labels", {"labels": {"nas"}}),
        ("categories", {"categories": {"helpers": "storage"}}),
        ("area", {"area_id": "office"}),
        ("hidden by the user", {"hidden_by": er.RegistryEntryHider.USER}),
        ("disabled by the user", {"disabled_by": er.RegistryEntryDisabler.USER}),
        ("voice alias", {"aliases": {"nas accounts"}}),
        pytest.param(
            "hand-edited entity ID",
            {"new_entity_id": "sensor.my_nas_accounts"},
            marks=pytest.mark.skipif(
                not _REGENERATE_AVAILABLE,
                reason="Home Assistant cannot say what the generated ID would be before 2026.2",
            ),
        ),
    ],
)
async def test_narrowing_keeps_a_row_the_user_customised(
    hass: HomeAssistant,
    mock_aiounas: AsyncMock,
    config_entry: MockConfigEntry,
    customization: str,
    changes: dict[str, Any],
) -> None:
    """Whatever the user set on a row must survive the reading leaving scope.

    Removing the row would remove the customisation with it; keeping it costs an
    `unavailable` row, which the user can delete once they no longer want it.
    """
    await _setup(hass, config_entry)
    registry = er.async_get(hass)
    prefix = config_entry.unique_id
    accounts = registry.async_get_entity_id("sensor", DOMAIN, f"{prefix}_user_count")
    logs = registry.async_get_entity_id("sensor", DOMAIN, f"{prefix}_log_entries")
    assert accounts and logs
    # The label and the area a row can name have to exist.
    lr.async_get(hass).async_create("nas")
    ar.async_get(hass).async_create("office")
    registry.async_update_entity(accounts, **changes)

    await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    narrow = await _all_caps(users=False, logs=False)
    with patch("custom_components.unifi_unas_rest.probe", AsyncMock(return_value=narrow)):
        assert await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    kept = registry.async_get_entity_id("sensor", DOMAIN, f"{prefix}_user_count")
    assert kept is not None, f"a row customised by its {customization} was removed"
    # The other branch, in the same run: an untouched row of a reading that left
    # scope is still removed, so keeping customised rows did not disable pruning.
    assert registry.async_get_entity_id("sensor", DOMAIN, f"{prefix}_log_entries") is None


async def test_narrowing_still_removes_a_row_only_the_integration_touched(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    """Home Assistant's own bookkeeping must not read as the user's work.

    Two things look like customisation and are not: the computed-name alias
    every row carries, and the unit and precision the core writes into
    `options` at setup. A share usage sensor carries both.
    """
    await _setup(hass, config_entry)
    registry = er.async_get(hass)
    share_rows = [
        e
        for e in er.async_entries_for_config_entry(registry, config_entry.entry_id)
        if e.unique_id.startswith(f"{config_entry.unique_id}_share")
    ]
    assert share_rows
    # The case this test exists for: at least one of them carries core-written options.
    assert any(e.options for e in share_rows)

    await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    narrow = await _all_caps(shares=False)
    with patch("custom_components.unifi_unas_rest.probe", AsyncMock(return_value=narrow)):
        assert await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    left = [
        e
        for e in er.async_entries_for_config_entry(registry, config_entry.entry_id)
        if e.unique_id.startswith(f"{config_entry.unique_id}_share")
    ]
    assert left == []


async def test_narrowing_removes_a_row_the_integration_disabled(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    """Disabled by the integration is a default, not a choice the user made."""
    await _setup(hass, config_entry)
    registry = er.async_get(hass)
    logs = registry.async_get_entity_id("sensor", DOMAIN, f"{config_entry.unique_id}_log_entries")
    assert logs
    registry.async_update_entity(logs, disabled_by=er.RegistryEntryDisabler.INTEGRATION)

    await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    narrow = await _all_caps(logs=False)
    with patch("custom_components.unifi_unas_rest.probe", AsyncMock(return_value=narrow)):
        assert await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    assert (
        registry.async_get_entity_id("sensor", DOMAIN, f"{config_entry.unique_id}_log_entries")
        is None
    )


async def test_device_card_follows_firmware_after_console_update(
    hass: HomeAssistant, mock_aiounas: AsyncMock, config_entry: MockConfigEntry
) -> None:
    """The console's card shows the firmware it runs now, not the one at setup.

    The hub device is registered once at setup; a console that is updated while
    Home Assistant keeps running must be reflected on the card without a reload.
    """
    await _setup(hass, config_entry)
    hub = _device(hass, config_entry, config_entry.entry_id)
    assert hub is not None
    before = hub.sw_version

    coordinator = config_entry.runtime_data.coordinator
    info = coordinator.data.device_info
    mock_aiounas.get_device_info.return_value = replace(info, firmware_version="99.1.8")
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    hub = _device(hass, config_entry, config_entry.entry_id)
    assert hub is not None
    assert hub.sw_version == "99.1.8" != before
