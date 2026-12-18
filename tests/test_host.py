"""Test host syntax and DNS-name retention in the transport."""

import pytest

from custom_components.venta.host import normalize_host
from custom_components.venta.venta_strategy import (
    VentaApiHostDefinition,
    VentaHttpStrategy,
    VentaTcpStrategy,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("air-humidifier.fritz.box", "air-humidifier.fritz.box"),
        ("LWx5-device.local", "LWx5-device.local"),
        ("  example-device.local.  ", "example-device.local."),
        ("192.168.1.100", "192.168.1.100"),
        ("[2001:db8::1]", "2001:db8::1"),
        ("humidifier", "humidifier"),
    ],
)
def test_valid_host(value, expected):
    assert normalize_host(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "",
        "https://device.local",
        "device.local:80",
        "device.local/path",
        "user@device.local",
        "device..local",
        "-device.local",
        "device-.local",
        "[device.local]",
        "999.999.999.999",
        "two words.local",
    ],
)
def test_invalid_host(value):
    with pytest.raises(ValueError):
        normalize_host(value)


def test_transports_retain_dns_name():
    host = VentaApiHostDefinition("humidifier-device.fritz.box", 80)
    assert VentaHttpStrategy(host)._url == "http://humidifier-device.fritz.box:80"
    assert VentaTcpStrategy(host)._host_definition.host == host.host


def test_ipv6_url_brackets():
    assert (
        VentaHttpStrategy(VentaApiHostDefinition("2001:db8::1", 80))._url
        == "http://[2001:db8::1]:80"
    )
