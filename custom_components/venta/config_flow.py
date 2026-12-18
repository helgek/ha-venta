"""Config flow for Venta integration."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from datetime import timedelta
from enum import IntEnum
from json import JSONDecodeError
from typing import Any

import homeassistant.helpers.config_validation as cv
import voluptuous as vol
from aiohttp import ClientError
from homeassistant import config_entries
from homeassistant.const import (
    CONF_API_VERSION,
    CONF_HOST,
    CONF_MAC,
    CONF_SCAN_INTERVAL,
)
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    AUTO_API_VERSION,
    CONF_API_DEFINITION_ID,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .host import normalize_host
from .venta import (
    VentaApiDefinition,
    VentaApiVersion,
    VentaApiVersionError,
    VentaDevice,
    VentaDeviceNotReadyError,
)

_LOGGER = logging.getLogger(__name__)


STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Required(
            CONF_API_VERSION, default=AUTO_API_VERSION
        ): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[
                    AUTO_API_VERSION,
                    *[str(entry.value) for entry in list(VentaApiVersion)],
                ],
                translation_key="api_version",
                mode=selector.SelectSelectorMode.DROPDOWN,
            ),
        ),
        vol.Optional(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): vol.All(
            cv.positive_int, vol.Range(min=1)
        ),
    }
)


class ConfigVersion(IntEnum):
    """Config version."""

    V1 = 1
    V2 = 2
    V3 = 3
    V4 = 4
    V5 = 5


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Venta."""

    VERSION = max(ConfigVersion)

    @staticmethod
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,  # noqa: ARG004
    ) -> config_entries.OptionsFlow:
        """Create the options flow."""
        return OptionsFlowHandler()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                host = normalize_host(user_input[CONF_HOST])
            except ValueError:
                return self.async_show_form(
                    step_id="user",
                    data_schema=STEP_USER_DATA_SCHEMA,
                    errors={CONF_HOST: "invalid_host"},
                )
            update_interval = timedelta(
                seconds=user_input.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            )
            try:
                async with asyncio.timeout(30):
                    api_version = (
                        int(user_input[CONF_API_VERSION])
                        if user_input[CONF_API_VERSION] != AUTO_API_VERSION
                        else None
                    )
                    device = VentaDevice(
                        host,
                        update_interval,
                        None,
                        async_get_clientsession(self.hass),
                    )
                    await device.detect_api(api_version=api_version)
                    await device.init()
            except (
                asyncio.TimeoutError,
                ClientError,
                VentaDeviceNotReadyError,
                JSONDecodeError,
            ) as err:
                _LOGGER.debug("Cannot connect to %s: %r", host, err)
                errors["base"] = "cannot_connect"
            except VentaApiVersionError:
                _LOGGER.debug("Cannot detect the api version")
                errors["base"] = "cannot_detect_api_version"
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected exception")
                errors["base"] = "unknown"
            else:
                return await self._create_entry(
                    device.host,
                    device.update_interval,
                    device.api_definition,
                    device.mac,
                )

        return self.async_show_form(
            step_id="user", data_schema=STEP_USER_DATA_SCHEMA, errors=errors
        )

    async def _create_entry(
        self,
        host: str,
        update_interval: timedelta,
        api_definition: VentaApiDefinition,
        mac: str,
    ) -> FlowResult:
        """Register new entry."""
        if not self.unique_id:
            await self.async_set_unique_id(mac)
        self._abort_if_unique_id_configured()

        return self.async_create_entry(
            title=host,
            data={
                CONF_HOST: host,
                CONF_API_VERSION: api_definition.version.value,
                CONF_API_DEFINITION_ID: api_definition.id,
                CONF_MAC: mac,
                CONF_SCAN_INTERVAL: int(update_interval.total_seconds()),
            },
        )


class OptionsFlowHandler(config_entries.OptionsFlow):
    """Handle changes to an existing Venta device without recreating entities."""

    async def _validate_changed_host(
        self, host: str, data: Mapping[str, Any], interval: int
    ) -> str | None:
        """Check the new address using the configured API and device identity."""
        try:
            async with asyncio.timeout(30):
                device = VentaDevice(
                    host,
                    timedelta(seconds=interval),
                    data[CONF_API_DEFINITION_ID],
                    async_get_clientsession(self.hass),
                )
                await device.init()
        except (
            TimeoutError,
            ClientError,
            OSError,
            VentaDeviceNotReadyError,
            VentaApiVersionError,
            JSONDecodeError,
        ) as err:
            _LOGGER.debug("Cannot connect to new Venta host %s: %r", host, err)
            return "cannot_connect"
        except Exception:  # pylint: disable=broad-except
            _LOGGER.exception("Unexpected error validating new Venta host")
            return "unknown"

        old_mac = data.get(CONF_MAC)
        if (
            not isinstance(old_mac, str)
            or not old_mac
            or not isinstance(device.mac, str)
            or old_mac.casefold() != device.mac.casefold()
        ):
            return "different_device"
        return None

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Change the host or scan interval in place."""
        data = self.config_entry.data
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                host = normalize_host(user_input.get(CONF_HOST, data[CONF_HOST]))
            except ValueError:
                errors[CONF_HOST] = "invalid_host"
            else:
                interval = user_input.get(
                    CONF_SCAN_INTERVAL,
                    data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                )
                if host != data[CONF_HOST]:
                    error = await self._validate_changed_host(host, data, interval)
                    if error:
                        errors[CONF_HOST] = error
                if not errors:
                    updated = {**data, **user_input, CONF_HOST: host}
                    # Preserve a custom title; update an address-based title only.
                    if (
                        host != data[CONF_HOST]
                        and self.config_entry.title == data[CONF_HOST]
                    ):
                        self.hass.config_entries.async_update_entry(
                            self.config_entry, data=updated, title=host
                        )
                    else:
                        self.hass.config_entries.async_update_entry(
                            self.config_entry, data=updated
                        )
                    # Loaded entries already have the integration's update listener.
                    # If the old address made setup fail, that listener is absent.
                    if (
                        host != data[CONF_HOST]
                        and self.config_entry.state
                        in (
                            config_entries.ConfigEntryState.SETUP_RETRY,
                            config_entries.ConfigEntryState.SETUP_ERROR,
                            config_entries.ConfigEntryState.NOT_LOADED,
                        )
                        and self.config_entry.disabled_by is None
                    ):
                        self.hass.config_entries.async_schedule_reload(
                            self.config_entry.entry_id
                        )
                    return self.async_create_entry(title="", data={})

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_HOST, default=data[CONF_HOST]): str,
                    vol.Optional(
                        CONF_SCAN_INTERVAL,
                        default=data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                    ): vol.All(cv.positive_int, vol.Range(min=1)),
                }
            ),
            errors=errors,
        )
