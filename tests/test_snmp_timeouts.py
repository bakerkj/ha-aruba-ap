# Copyright (c) 2026 Kenneth Baker <bakerkj@umich.edu>
# All rights reserved.

"""Tests that the SNMP helpers' timeout and retry settings reach the transport.

puresnmp's Client passes its own config's timeout and retries to the sender on
every request. Settings bound into the sender (functools.partial) were silently
overridden, so every request ran at puresnmp's defaults (6 s x 10 retries) and
an unreachable controller cost 60 s per call. These tests record what the
transport is actually asked to use.
"""

from collections.abc import Generator
from typing import Any
from unittest.mock import patch

import pytest
from puresnmp import Client
from puresnmp.exc import Timeout

from custom_components.aruba_instant_ap import snmp_helper

_HOST = "192.0.2.1"
_SYS_NAME = "1.3.6.1.2.1.1.5.0"


@pytest.fixture
def sends() -> Generator[list[dict[str, Any]]]:
    """Swap in a transport that records its timeout/retries and never answers."""
    recorded: list[dict[str, Any]] = []

    async def _sender(
        endpoint: Any, packet: bytes, timeout: int = 1, retries: int = 10, **_: Any
    ) -> bytes:
        recorded.append({"timeout": timeout, "retries": retries})
        raise Timeout("no answer")

    class _RecordingClient(Client):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            kwargs["sender"] = _sender
            super().__init__(*args, **kwargs)

    with patch.object(snmp_helper, "Client", _RecordingClient):
        yield recorded


async def test_get_uses_requested_timeout_and_retries(sends):
    """A GET asks the transport for exactly the timeout/retries it was given."""
    result = await snmp_helper.async_snmp_get(
        _HOST, "public", 161, _SYS_NAME, timeout=5, retries=1
    )

    assert result is None
    assert sends == [{"timeout": 5, "retries": 1}]


async def test_walk_uses_requested_timeout_and_retries(sends):
    """A walk asks the transport for exactly the timeout/retries it was given."""
    result = await snmp_helper.async_snmp_walk(
        _HOST, "public", 161, "1.3.6.1.2.1.2.2.1.2", timeout=4, retries=2
    )

    assert result == {}
    assert sends
    assert all(s == {"timeout": 4, "retries": 2} for s in sends)


async def test_walk_defaults_reach_the_transport(sends):
    """The helper's own 10 s / 3 defaults apply, not puresnmp's 6 / 10."""
    await snmp_helper.async_snmp_walk(_HOST, "public", 161, "1.3.6.1.2.1.2.2.1.2")

    assert sends
    assert all(s == {"timeout": 10, "retries": 3} for s in sends)
