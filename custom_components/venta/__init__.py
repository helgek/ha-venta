"""The Venta integration."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from json import JSONDecodeError

from aiohttp import ClientConnectionError
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONF_API_VERSION,
    CONF_HOST,
    CONF_MAC,
    CONF_SCAN_INTERVAL,
    Platform,
    UnitOfRatio,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_interval

from .airsense_device import AIRSENSE_API_DEFINITION_ID, AirSenseDevice
from .config_flow import ConfigVersion
from .const import (
    CONF_API_DEFINITION_ID,
    CONF_DNS_SERVER,
    CONF_RESOLVED_IP,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .host import is_ip_address, resolve_addresses, same_device
from .venta import (
    API_DEFINITIONS,
    VentaApi,
    VentaApiVersion,
    VentaDataUpdateCoordinator,
    VentaDevice,
    VentaDeviceNotReadyError,
)

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.HUMIDIFIER,
    Platform.SENSOR,
    Platform.LIGHT,
    Platform.SELECT,
    Platform.BINARY_SENSOR,
    Platform.SWITCH,
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Venta from a config entry."""
    conf = entry.data
    if entry.unique_id is None:
        hass.config_entries.async_update_entry(entry, unique_id=conf[CONF_MAC])

    if is_ip_address(conf[CONF_HOST]):
        api = await venta_api_setup(
            hass,
            conf[CONF_HOST],
            timedelta(seconds=conf.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)),
            conf[CONF_API_DEFINITION_ID],
        )
    else:
        api = await _async_setup_dns_api(hass, entry)
    if not api:
        return False

    coordinator = VentaDataUpdateCoordinator(hass, api)

    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    entry.async_on_unload(entry.add_update_listener(async_update_options))
    if not is_ip_address(conf[CONF_HOST]):
        _async_start_address_tracker(hass, entry, api.device.host)

    return True


async def _async_verified_api(
    hass: HomeAssistant, entry: ConfigEntry, address: str
) -> VentaApi | None:
    """Read the status at a numeric address, then verify the device identity."""
    conf = entry.data
    try:
        api = await venta_api_setup(
            hass,
            address,
            timedelta(seconds=conf.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)),
            conf[CONF_API_DEFINITION_ID],
        )
    except ConfigEntryNotReady:
        return None
    if api is not None and same_device(conf.get(CONF_MAC), api.device.mac):
        return api
    if api is not None:
        _LOGGER.warning("Venta DNS address %s returned a different device", address)
    return None


async def _async_dns_answers(entry: ConfigEntry) -> tuple[str, ...]:
    """Look up the host without interrupting an existing connection on failure."""
    try:
        return await resolve_addresses(
            entry.data[CONF_HOST], entry.data.get(CONF_DNS_SERVER, "")
        )
    except (OSError, TimeoutError) as err:
        _LOGGER.debug("Venta DNS lookup failed for %s: %s", entry.data[CONF_HOST], err)
        return ()


async def _async_setup_dns_api(hass: HomeAssistant, entry: ConfigEntry) -> VentaApi:
    """Connect to a verified numeric IP, retaining a working cached IP if needed."""
    cached = entry.data.get(CONF_RESOLVED_IP)
    answers = await _async_dns_answers(entry)
    candidates = list(answers)
    if cached and is_ip_address(cached):
        if cached in candidates:
            candidates.remove(cached)
            candidates.insert(0, cached)
        else:
            candidates.append(cached)

    for address in candidates:
        api = await _async_verified_api(hass, entry, address)
        if api is not None:
            if address != cached:
                # The update listener is registered after setup; no extra reload.
                hass.config_entries.async_update_entry(
                    entry, data={**entry.data, CONF_RESOLVED_IP: address}
                )
            return api

    raise ConfigEntryNotReady(
        f"No verified IP address available for {entry.data[CONF_HOST]}"
    )


@callback
def _async_start_address_tracker(
    hass: HomeAssistant, entry: ConfigEntry, current_ip: str
) -> None:
    """Check DNS every minute and reload only on a verified address change."""
    host = entry.data[CONF_HOST]
    dns_server = entry.data.get(CONF_DNS_SERVER, "")
    lock = asyncio.Lock()
    stopped = False

    def stale() -> bool:
        return (
            stopped
            or entry.data[CONF_HOST] != host
            or entry.data.get(CONF_DNS_SERVER, "") != dns_server
            or entry.data.get(CONF_RESOLVED_IP) != current_ip
        )

    async def check_address(_now: datetime) -> None:
        if stopped or lock.locked():
            return
        async with lock:
            answers = await _async_dns_answers(entry)
            if stale() or current_ip in answers:
                return
            for address in answers:
                api = await _async_verified_api(hass, entry, address)
                if stale():
                    return
                if api is None:
                    continue
                _LOGGER.info(
                    "Venta %s changed IP from %s to %s; reloading integration",
                    host,
                    current_ip,
                    address,
                )
                # The normal entry update listener schedules the reload.
                # A subsequent tick sees the changed persisted address and exits.
                hass.config_entries.async_update_entry(
                    entry, data={**entry.data, CONF_RESOLVED_IP: address}
                )
                return

    unsubscribe = async_track_time_interval(
        hass, check_address, timedelta(minutes=1)
    )

    @callback
    def stop() -> None:
        nonlocal stopped
        stopped = True
        unsubscribe()

    entry.async_on_unload(stop)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hass.data[DOMAIN].pop(entry.entry_id)

    return unload_ok


async def venta_api_setup(
    hass: HomeAssistant,
    host: str,
    update_interval: timedelta,
    api_definition_id: str,
) -> VentaApi | None:
    """Create a Venta instance only once."""
    session = async_get_clientsession(hass)
    try:
        async with asyncio.timeout(10):
            device_class = (
                AirSenseDevice
                if api_definition_id == AIRSENSE_API_DEFINITION_ID
                else VentaDevice
            )
            device = device_class(host, update_interval, api_definition_id, session)
            await device.init()
    except asyncio.TimeoutError as err:
        _LOGGER.debug("Connection to %s timed out", host, exc_info=err)
        raise ConfigEntryNotReady from err
    except (ClientConnectionError, VentaDeviceNotReadyError, JSONDecodeError) as err:
        _LOGGER.debug("Unable to connect to %s", host, exc_info=err)
        raise ConfigEntryNotReady from err
    except Exception as err:  # pylint: disable=broad-except
        _LOGGER.error("Unexpected error creating device %s", host, exc_info=err)
        return None

    api = VentaApi(device)

    return api


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate old entry."""
    _LOGGER.debug("Migrating from version %s", entry.version)

    if entry.version == ConfigVersion.V1:
        hass.config_entries.async_update_entry(
            entry,
            data={**entry.data, CONF_API_VERSION: VentaApiVersion.V2.value},
            version=ConfigVersion.V2,
        )
    if entry.version == ConfigVersion.V2:
        hass.config_entries.async_update_entry(entry, version=ConfigVersion.V3)
    if entry.version == ConfigVersion.V3:
        api_version = entry.data[CONF_API_VERSION]
        api_definition = [
            api for api in API_DEFINITIONS if api.version.value == api_version
        ][0]
        hass.config_entries.async_update_entry(
            entry,
            data={**entry.data, CONF_API_DEFINITION_ID: api_definition.id},
            version=ConfigVersion.V4,
        )

    if entry.version == ConfigVersion.V4:
        if entry.data.get(CONF_API_DEFINITION_ID) == AIRSENSE_API_DEFINITION_ID:
            registry = er.async_get(hass)
            for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
                if (
                    entity.domain != "sensor"
                    or not entity.unique_id.endswith(("-voc", "-toluene"))
                    or entity.unit_of_measurement is not None
                    or "unit_of_measurement" in entity.options.get("sensor", {})
                ):
                    continue
                registry.async_update_entity_options(
                    entity.entity_id,
                    "sensor.private",
                    {
                        **entity.options.get("sensor.private", {}),
                        "suggested_unit_of_measurement": UnitOfRatio.PARTS_PER_BILLION,
                    },
                )
        hass.config_entries.async_update_entry(entry, version=ConfigVersion.V5)

    _LOGGER.debug("Migration to version %s successful", entry.version)

    return True


async def async_update_options(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Update options."""
    await hass.config_entries.async_reload(entry.entry_id)
