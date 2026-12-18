"""DNS resolution and automatic IP recovery regression tests."""

from __future__ import annotations

import asyncio
import socket
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.const import CONF_HOST, CONF_MAC
from homeassistant.exceptions import ConfigEntryNotReady

from custom_components.venta import (
    _async_setup_dns_api,
    _async_start_address_tracker,
    async_update_options,
)
from custom_components.venta.const import (
    CONF_API_DEFINITION_ID,
    CONF_DNS_SERVER,
    CONF_RESOLVED_IP,
)
from custom_components.venta.host import normalize_dns_server, resolve_addresses

HOST = "humidifier-device.fritz.box"
OLD_IP = "192.0.2.10"
NEW_IP = "192.0.2.11"
DNS = "192.0.2.1"
MAC = "00:11:22:33:44:55"


async def test_literal_address_skips_dns():
    with patch("custom_components.venta.host.AsyncResolver") as resolver:
        assert await resolve_addresses(OLD_IP, DNS) == (OLD_IP,)
    resolver.assert_not_called()


async def test_system_lookup_returns_numeric_ipv4_first():
    results = [
        (socket.AF_INET6, socket.SOCK_STREAM, 0, "", ("2001:db8::1", 0, 0, 0)),
        (socket.AF_INET, socket.SOCK_STREAM, 0, "", (OLD_IP, 0)),
        (socket.AF_INET, socket.SOCK_STREAM, 0, "", (OLD_IP, 0)),
    ]
    with patch.object(
        asyncio.get_running_loop(), "getaddrinfo", AsyncMock(return_value=results)
    ):
        assert await resolve_addresses(HOST) == (OLD_IP, "2001:db8::1")


async def test_direct_dns_server_used_only_for_resolution():
    with patch("custom_components.venta.host.AsyncResolver") as factory:
        resolver = factory.return_value
        resolver.resolve = AsyncMock(return_value=[{"host": NEW_IP}])
        resolver.close = AsyncMock()
        assert await resolve_addresses(HOST, DNS) == (NEW_IP,)
        factory.assert_called_once_with(nameservers=[DNS])
        resolver.resolve.assert_awaited_once_with(HOST, family=socket.AF_UNSPEC)
        resolver.close.assert_awaited_once()


def test_dns_server_must_be_an_ip():
    assert normalize_dns_server(" ") == ""
    assert normalize_dns_server(DNS) == DNS
    with pytest.raises(ValueError):
        normalize_dns_server(HOST)


def make_entry(cached=OLD_IP):
    entry = MagicMock()
    entry.entry_id = "test_entry"
    entry.data = {
        CONF_HOST: HOST,
        CONF_DNS_SERVER: DNS,
        CONF_MAC: MAC,
        CONF_API_DEFINITION_ID: "3/status/action",
    }
    if cached:
        entry.data[CONF_RESOLVED_IP] = cached
    hass = MagicMock()

    def update(config_entry, *, data):
        config_entry.data = data

    hass.config_entries.async_update_entry.side_effect = update
    return hass, entry


def make_api(address, mac=MAC):
    api = MagicMock()
    api.device.host = address
    api.device.mac = mac
    return api


async def test_initial_dns_setup_stores_numeric_address():
    hass, entry = make_entry(cached=None)
    api = make_api(NEW_IP)
    with (
        patch("custom_components.venta.resolve_addresses", return_value=(NEW_IP,)),
        patch("custom_components.venta.venta_api_setup", return_value=api) as setup,
    ):
        assert await _async_setup_dns_api(hass, entry) is api
        assert setup.call_args.args[1] == NEW_IP
    assert entry.data[CONF_HOST] == HOST
    assert entry.data[CONF_RESOLVED_IP] == NEW_IP


async def test_dns_failure_during_startup_preserves_verified_cache():
    hass, entry = make_entry()
    api = make_api(OLD_IP)
    with (
        patch(
            "custom_components.venta.resolve_addresses",
            side_effect=OSError("DNS unavailable"),
        ),
        patch("custom_components.venta.venta_api_setup", return_value=api) as setup,
    ):
        assert await _async_setup_dns_api(hass, entry) is api
        assert setup.call_args.args[1] == OLD_IP
    hass.config_entries.async_update_entry.assert_not_called()


async def test_unverified_dns_setup_retries_instead_of_using_wrong_device():
    hass, entry = make_entry(cached=None)
    with (
        patch("custom_components.venta.resolve_addresses", return_value=(NEW_IP,)),
        patch(
            "custom_components.venta.venta_api_setup",
            return_value=make_api(NEW_IP, "wrong"),
        ),
        pytest.raises(ConfigEntryNotReady),
    ):
        await _async_setup_dns_api(hass, entry)
    hass.config_entries.async_update_entry.assert_not_called()


@pytest.mark.parametrize(
    ("answers", "error", "mac", "should_update"),
    [
        ((OLD_IP,), None, MAC, False),
        ((OLD_IP, NEW_IP), None, MAC, False),
        ((), OSError("DNS unavailable"), MAC, False),
        ((NEW_IP,), None, "wrong", False),
        ((NEW_IP,), None, MAC, True),
    ],
)
async def test_tracker_only_updates_verified_new_ip(answers, error, mac, should_update):
    hass, entry = make_entry()
    with (
        patch("custom_components.venta.async_track_time_interval") as track,
        patch(
            "custom_components.venta.resolve_addresses",
            return_value=answers,
            side_effect=error,
        ) as resolve,
        patch(
            "custom_components.venta.venta_api_setup",
            return_value=make_api(NEW_IP, mac),
        ) as setup,
    ):
        _async_start_address_tracker(hass, entry, OLD_IP)
        assert track.call_args.args[2] == timedelta(minutes=1)
        check = track.call_args.args[1]
        await check(datetime.now(timezone.utc))
        resolve.assert_awaited_once_with(HOST, DNS)
        if should_update:
            assert entry.data[CONF_HOST] == HOST
            assert entry.data[CONF_RESOLVED_IP] == NEW_IP
            assert setup.call_args.args[1] == NEW_IP
            await check(datetime.now(timezone.utc))
            hass.config_entries.async_update_entry.assert_called_once()
            # Home Assistant calls the existing update listener on entry change.
            hass.config_entries.async_reload = AsyncMock()
            await async_update_options(hass, entry)
            hass.config_entries.async_reload.assert_awaited_once_with(entry.entry_id)
        else:
            assert entry.data[CONF_RESOLVED_IP] == OLD_IP
            hass.config_entries.async_update_entry.assert_not_called()
        stop = entry.async_on_unload.call_args.args[0]
        stop()
        track.return_value.assert_called_once()
        resolve.reset_mock()
        await check(datetime.now(timezone.utc))
        resolve.assert_not_called()


async def test_tracker_does_not_overwrite_new_user_settings_after_probe():
    hass, entry = make_entry()

    async def change_config(*_args):
        entry.data = {**entry.data, CONF_HOST: "different.local"}
        return make_api(NEW_IP)

    with (
        patch("custom_components.venta.async_track_time_interval") as track,
        patch("custom_components.venta.resolve_addresses", return_value=(NEW_IP,)),
        patch("custom_components.venta.venta_api_setup", side_effect=change_config),
    ):
        _async_start_address_tracker(hass, entry, OLD_IP)
        await track.call_args.args[1](datetime.now(timezone.utc))
    hass.config_entries.async_update_entry.assert_not_called()
