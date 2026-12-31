"""Exception hierarchy tests."""

from __future__ import annotations

import ssl

import aiohttp
import pytest
from aiohttp.client_reqrep import ConnectionKey

from aiounas.exceptions import (
    UnasApiError,
    UnasAuthError,
    UnasConnectionError,
    UnasError,
    describe,
)


def test_subclasses_of_base() -> None:
    assert issubclass(UnasAuthError, UnasError)
    assert issubclass(UnasConnectionError, UnasError)
    assert issubclass(UnasApiError, UnasError)


def test_error_carries_message() -> None:
    with pytest.raises(UnasError, match="boom"):
        raise UnasAuthError("boom")


def test_api_error_carries_status() -> None:
    err = UnasApiError("bad", status=500)
    assert err.status == 500


def test_describe_never_returns_empty_text() -> None:
    """A bare timeout has no message; the text must still name the cause."""
    assert describe(TimeoutError()) == "TimeoutError"
    assert describe(OSError("refused")) == "refused"


_PIN = aiohttp.Fingerprint(b"\0" * 32)


# A privileged port nothing listens on. A "free" port picked by the test does not
# refuse reliably on every host: some accept the connection and then drop it.
_REFUSED_PORT = 1


def _key(ssl_setting: bool | aiohttp.Fingerprint) -> ConnectionKey:
    return ConnectionKey("console.test", 444, True, ssl_setting, None, None, None)


@pytest.mark.parametrize(
    ("scheme", "ssl_setting"),
    [("https", _PIN), ("https", True), ("http", True)],
    ids=["pinned", "default-tls", "no-tls"],
)
async def test_describe_names_host_and_cause_of_a_refused_connection(
    scheme: str, ssl_setting: bool | aiohttp.Fingerprint
) -> None:
    port = _REFUSED_PORT
    async with aiohttp.ClientSession() as session:
        with pytest.raises(aiohttp.ClientConnectorError) as caught:
            await session.get(f"{scheme}://127.0.0.1:{port}/", ssl=ssl_setting)

    text = describe(caught.value)

    assert text == f"Cannot connect to host 127.0.0.1:{port}: {caught.value.os_error}"
    assert "ssl:" not in text and "<aiohttp" not in text


def test_describe_keeps_the_cause_of_a_dns_failure() -> None:
    # Absent before aiohttp 3.10, where a DNS failure is the plain connector error.
    dns_error = getattr(aiohttp, "ClientConnectorDNSError", aiohttp.ClientConnectorError)
    err = dns_error(_key(_PIN), OSError(None, "DNS lookup failed"))

    assert describe(err) == (
        "Cannot connect to host console.test:444: [Errno None] DNS lookup failed"
    )


def test_describe_keeps_the_cause_of_a_refused_certificate() -> None:
    cause = ssl.SSLCertVerificationError("self-signed certificate")
    err = aiohttp.ClientConnectorCertificateError(_key(True), cause)

    text = describe(err)

    assert text.startswith("Cannot connect to host console.test:444: SSLCertVerificationError: ")
    assert "self-signed certificate" in text


def test_describe_names_a_connector_error_that_has_no_text() -> None:
    err = aiohttp.ClientConnectorError(_key(_PIN), OSError())

    assert describe(err) == "Cannot connect to host console.test:444: OSError"
