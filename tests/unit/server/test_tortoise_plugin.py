"""Unit tests for the Tortoise ORM lifespan."""

from unittest.mock import AsyncMock

import pytest

from vapi.config import settings
from vapi.server import tortoise_plugin

pytestmark = pytest.mark.anyio


async def test_lifespan_bootstraps_admin_and_closes_connections_on_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify startup passes the bootstrap settings through and closes connections when it fails."""
    # Given a lifespan whose database calls are stubbed and whose bootstrap fails
    tortoise = AsyncMock()
    bootstrap = AsyncMock(side_effect=RuntimeError("bootstrap failed"))
    monkeypatch.setattr(tortoise_plugin, "Tortoise", tortoise)
    monkeypatch.setattr(tortoise_plugin, "warn_if_reference_data_stale", AsyncMock())
    monkeypatch.setattr(tortoise_plugin, "bootstrap_global_admin", bootstrap)

    # When the lifespan starts
    with pytest.raises(RuntimeError, match="bootstrap failed"):
        async with tortoise_plugin.tortoise_lifespan(object()):
            pass

    # Then the bootstrap got the configured settings and the connections were closed
    bootstrap.assert_awaited_once_with(settings.bootstrap_admin)
    tortoise.close_connections.assert_awaited_once()
