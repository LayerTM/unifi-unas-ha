"""The UniFi UNAS (non-invasive) integration."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from homeassistant.config_entries import ConfigEntries, ConfigEntry
from homeassistant.const import (
    CONF_API_KEY,
    CONF_HOST,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    CONF_USERNAME,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceEntry

from .aiounas import (
    ApiKeyAuth,
    Capabilities,
    SessionAuth,
    TlsMode,
    UnasActionClient,
    UnasApiError,
    UnasAuthError,
    UnasCertificateMismatch,
    UnasClient,
    UnasConnectionError,
    probe,
)
from .aiounas.auth import AbstractAuth
from .const import (
    CONF_ENABLE_CONTROLS,
    DEFAULT_ENABLE_CONTROLS,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    ISSUE_TLS_INSECURE,
    PLATFORMS,
)
from .coordinator import UnasDataUpdateCoordinator
from .entity import hub_device_fields
from .issues import clear_cert_mismatch, clear_storage_issues, raise_cert_mismatch
from .scope import prune_registry, readings_out_of_scope
from .tls import ssl_for_entry, tls_mode_of

_LOGGER = logging.getLogger(__name__)

# Home Assistant 2026.11 made `None` the result of a successful setup or unload,
# and a failure is raised so that it carries its reason. A boolean is still
# accepted from a custom integration without a word: core hands it to its usage
# report, which so far only acts on core's own integrations. Older releases
# accept only a boolean and fail a setup that returns anything else. Which
# contract applies is asked of core rather than of a version number: the raising
# unload arrived with it. That keeps the 2025.8 floor this integration supports,
# with nothing to revisit when the boolean form goes.
_RESULT_IS_NONE = hasattr(ConfigEntries, "async_unload_platforms_or_raise")


def _succeeded() -> bool | None:
    """Return what the running core takes as a successful entry method."""
    return None if _RESULT_IS_NONE else True


@dataclass
class UnasRuntimeData:
    """Per-entry runtime state."""

    coordinator: UnasDataUpdateCoordinator
    action_client: UnasActionClient | None


type UnasConfigEntry = ConfigEntry[UnasRuntimeData]


def build_auth(data: Mapping[str, Any]) -> AbstractAuth:
    """Construct the auth strategy from stored config-entry data."""
    if data.get(CONF_API_KEY):
        return ApiKeyAuth(data[CONF_API_KEY])
    return SessionAuth(data[CONF_USERNAME], data[CONF_PASSWORD])


async def async_setup_entry(hass: HomeAssistant, entry: UnasConfigEntry) -> bool | None:
    """Set up UniFi UNAS from a config entry."""
    data = entry.data
    port = data.get(CONF_PORT, DEFAULT_PORT)
    ssl = ssl_for_entry(data)
    # The trust is decided per request, so the shared verifying session is the
    # right one to take even when a self-signed certificate is being pinned.
    session = async_get_clientsession(hass)
    client = UnasClient(
        session, data[CONF_HOST], build_auth(data), port=port, use_ssl=True, ssl=ssl
    )

    try:
        await client.async_prepare()
        capabilities = await probe(client)
    except UnasCertificateMismatch as err:
        # NOT ConfigEntryAuthFailed: the credentials are fine and asking for them
        # again would teach the user to retype a password at exactly the moment
        # something may be impersonating their console. Raise a repair instead,
        # which shows both fingerprints and lets them accept the new one.
        raise_cert_mismatch(hass, entry, err)
        raise ConfigEntryNotReady(str(err)) from err
    except UnasAuthError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except (UnasConnectionError, UnasApiError) as err:
        # UnasApiError is what a console that is booting, updating or restarting
        # produces: it answers an API path with its web UI (non-JSON, or a
        # redirect). That is transient, and only ConfigEntryNotReady makes Home
        # Assistant retry; any other exception is a terminal setup error.
        raise ConfigEntryNotReady(str(err)) from err

    _async_review_tls(hass, entry)
    _log_readings_out_of_scope(entry, capabilities)

    scan_interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
    coordinator = UnasDataUpdateCoordinator(hass, entry, client, capabilities, scan_interval)
    await coordinator.async_config_entry_first_refresh()

    action_client: UnasActionClient | None = None
    if entry.options.get(CONF_ENABLE_CONTROLS, DEFAULT_ENABLE_CONTROLS):
        if data.get(CONF_API_KEY):
            # The UNAS API key is read-only (writes -> 401/500); control actions
            # require username/password auth. Don't create buttons that can't work.
            _LOGGER.warning(
                "UniFi UNAS controls are enabled but this entry uses API-key auth, "
                "which cannot perform writes. Reconfigure with a username/password "
                "(an owner account for power/firmware) to use control actions."
            )
        else:
            action_client = UnasActionClient(
                session,
                data[CONF_HOST],
                build_auth(data),
                port=port,
                use_ssl=True,
                ssl=ssl,
            )

    removed = prune_registry(hass, entry, capabilities, writes_available=action_client is not None)
    if removed:
        _LOGGER.info(
            "UniFi UNAS at %s: removed %d entities this entry's authentication "
            "can no longer produce: %s",
            data[CONF_HOST],
            len(removed),
            ", ".join(sorted(removed)),
        )

    entry.runtime_data = UnasRuntimeData(coordinator, action_client)
    # Register the hub before the platforms load: a sub-device can only be linked
    # to it by device-registry id, which does not exist until the hub does.
    hub = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, **hub_device_fields(coordinator)
    )
    coordinator.hub_device_id = hub.id

    @callback
    def _follow_firmware() -> None:
        # The hub is registered once, above; a console updated while Home
        # Assistant keeps running would otherwise show the old firmware until
        # the next reload.
        if (firmware := coordinator.data.device_info.firmware_version or None) is None:
            return
        # Unchanged values are a no-op in the registry.
        dr.async_get(hass).async_update_device(hub.id, sw_version=firmware)

    entry.async_on_unload(coordinator.async_add_listener(_follow_firmware))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return _succeeded()


async def async_unload_entry(hass: HomeAssistant, entry: UnasConfigEntry) -> bool | None:
    """Unload a config entry."""
    if _RESULT_IS_NONE:
        await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)
    elif not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    # Nothing polls any more, so nothing would ever withdraw these; the next
    # setup raises them again if the drives or pools are still at risk.
    clear_storage_issues(hass, entry)
    return _succeeded()


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: UnasConfigEntry, device: DeviceEntry
) -> bool:
    """Allow deleting a disk/pool/share sub-device that no longer exists.

    The hub device and any sub-device still present in the latest poll are kept;
    a stale one (a removed disk, pool or share) can be deleted by the user.
    """
    data = entry.runtime_data.coordinator.data
    prefix = f"{entry.entry_id}_"
    known = {entry.entry_id}
    known |= {f"{prefix}disk{disk.slot}" for disk in data.storage.disks}
    known |= {f"{prefix}pool{pool.id or pool.number}" for pool in data.storage.pools}
    known |= {f"{prefix}share{share.id}" for share in (data.shares or [])}
    return not any(ident in known for domain, ident in device.identifiers if domain == DOMAIN)


def _log_readings_out_of_scope(entry: UnasConfigEntry, capabilities: Capabilities) -> None:
    """Name the readings this API key is not authorized for, once, in the log.

    UniFi OS scopes an API key to device-level readings; shares, accounts,
    firmware detail, notifications and logs need a local account. No entities
    are created for them, which is right — but silently, so the only symptom
    was entities that never appeared, and that is what let a console refusing
    them with 401 instead of 403 look like a broken credential.

    A log line and not a repair: this is the documented, correct state of every
    API-key entry, and a notification that fires on a correct configuration is
    one people learn to dismiss. The same list reaches diagnostics, which is
    readable without raising anyone's log level, and README carries it as a
    table.
    """
    if not entry.data.get(CONF_API_KEY):
        return
    denied = readings_out_of_scope(capabilities)
    if denied:
        _LOGGER.info(
            "UniFi UNAS at %s: this API key is not authorized for %s, so no "
            "entities are created for them. UniFi OS scopes an API key to "
            "device-level readings; reconfigure with a local account to add them.",
            entry.data[CONF_HOST],
            ", ".join(denied),
        )


def _async_review_tls(hass: HomeAssistant, entry: UnasConfigEntry) -> None:
    """Clear a resolved mismatch, and flag an entry that verifies nothing.

    The insecure issue exists because entries created before pinning kept working
    unchanged on upgrade, which is deliberate — silently pinning whatever the
    console served during an upgrade would record a certificate nobody looked at.
    The user is asked once, here, and can dismiss it.
    """
    clear_cert_mismatch(hass, entry)
    issue_id = f"{ISSUE_TLS_INSECURE}_{entry.entry_id}"
    if tls_mode_of(entry.data) is not TlsMode.INSECURE:
        ir.async_delete_issue(hass, DOMAIN, issue_id)
        return
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id,
        is_fixable=True,
        severity=ir.IssueSeverity.WARNING,
        translation_key=ISSUE_TLS_INSECURE,
        translation_placeholders={"host": entry.data[CONF_HOST]},
        data={"entry_id": entry.entry_id},
    )
