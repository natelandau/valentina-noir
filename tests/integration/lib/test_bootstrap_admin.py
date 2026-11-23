"""Integration tests for creating the first global admin at startup."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

import pytest
from pydantic import SecretStr

from vapi.config.base import BootstrapAdminSettings
from vapi.db.sql_models.developer import Developer
from vapi.lib.bootstrap_admin import BootstrapAdminOutcome, bootstrap_global_admin
from vapi.lib.crypt import CryptService, hmac_sha256_hex

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable

    from pytest_mock import MockerFixture

pytestmark = pytest.mark.anyio

KEY = "k" * 40
USERNAME = "first-admin"
EMAIL = "first-admin@example.com"


@pytest.fixture(autouse=True)
async def no_active_global_admin() -> AsyncGenerator[None]:
    """Demote session-scoped global admins so each test starts from a cold-start database."""
    preserved_admin_ids = await Developer.filter(
        is_global_admin=True, is_archived=False
    ).values_list("id", flat=True)
    await Developer.filter(id__in=preserved_admin_ids).update(is_global_admin=False)
    yield
    await Developer.filter(id__in=preserved_admin_ids).update(is_global_admin=True)


@pytest.fixture
def bootstrap_config() -> BootstrapAdminSettings:
    """Return an enabled bootstrap config with a known key."""
    return BootstrapAdminSettings(username=USERNAME, email=EMAIL, api_key=SecretStr(KEY))


async def test_disabled_does_nothing() -> None:
    """Verify an unset bootstrap config leaves the developers untouched."""
    # Given no bootstrap settings
    count_before = await Developer.all().count()

    # When the bootstrap runs
    outcome = await bootstrap_global_admin(BootstrapAdminSettings())

    # Then nothing is created
    assert outcome == BootstrapAdminOutcome.DISABLED
    assert await Developer.all().count() == count_before


async def test_creates_global_admin_with_supplied_key(
    bootstrap_config: BootstrapAdminSettings,
) -> None:
    """Verify a cold start creates a global admin that authenticates with the supplied key."""
    # Given no global admin exists

    # When the bootstrap runs
    outcome = await bootstrap_global_admin(bootstrap_config)

    # Then a global admin holds the supplied key
    dev = await Developer.get(username=USERNAME)
    assert outcome == BootstrapAdminOutcome.CREATED
    assert dev.email == EMAIL
    assert dev.is_global_admin is True
    assert dev.hashed_api_key is not None
    assert await CryptService().verify(KEY, dev.hashed_api_key) is True
    assert dev.api_key_fingerprint == hmac_sha256_hex(data=KEY)
    assert dev.key_generated is not None


async def test_skips_when_active_global_admin_exists(
    bootstrap_config: BootstrapAdminSettings,
    developer_factory: Callable[..., Any],
    mocker: MockerFixture,
) -> None:
    """Verify an existing active global admin is left alone and the key is never read."""
    # Given an active global admin with a stored key
    existing = await developer_factory(
        is_global_admin=True, hashed_api_key="stored-hash", api_key_fingerprint="stored-fp"
    )
    count_before = await Developer.all().count()
    resolved_api_key_spy = mocker.spy(BootstrapAdminSettings, "resolved_api_key")

    # When the bootstrap runs
    outcome = await bootstrap_global_admin(bootstrap_config)

    # Then nothing changes and the key is never read
    reloaded = await Developer.get(id=existing.id)
    assert outcome == BootstrapAdminOutcome.ADMIN_EXISTS
    resolved_api_key_spy.assert_not_called()
    assert await Developer.all().count() == count_before
    assert reloaded.hashed_api_key == "stored-hash"
    assert reloaded.api_key_fingerprint == "stored-fp"


async def test_archived_global_admin_does_not_count(
    bootstrap_config: BootstrapAdminSettings, developer_factory: Callable[..., Any]
) -> None:
    """Verify an archived global admin does not stop the bootstrap."""
    # Given only an archived global admin
    await developer_factory(
        is_global_admin=True, is_archived=True, username="old-admin", email="old@example.com"
    )

    # When the bootstrap runs
    outcome = await bootstrap_global_admin(bootstrap_config)

    # Then a new global admin is created
    assert outcome == BootstrapAdminOutcome.CREATED
    assert await Developer.filter(username=USERNAME, is_global_admin=True).exists()


@pytest.mark.parametrize(
    ("field", "archived", "configured_username"),
    [
        pytest.param("username", False, USERNAME, id="active-username"),
        pytest.param("username", True, USERNAME, id="archived-username"),
        pytest.param("email", False, USERNAME, id="active-email"),
        pytest.param("email", True, USERNAME, id="archived-email"),
        pytest.param("username", True, "First-Admin", id="mixed-case-username"),
    ],
)
async def test_skips_on_username_or_email_collision(
    developer_factory: Callable[..., Any],
    caplog: pytest.LogCaptureFixture,
    field: str,
    archived: bool,
    configured_username: str,
) -> None:
    """Verify a developer owning the username or email blocks the bootstrap without changes."""
    # Given a bootstrap config, and a non-admin developer that owns its username or email
    bootstrap_config = BootstrapAdminSettings(
        username=configured_username, email=EMAIL, api_key=SecretStr(KEY)
    )
    identity = {"username": USERNAME} if field == "username" else {"email": EMAIL}
    existing = await developer_factory(
        is_archived=archived, hashed_api_key="stored-hash", **identity
    )
    count_before = await Developer.all().count()

    # When the bootstrap runs
    with caplog.at_level(logging.DEBUG, logger="vapi"):
        outcome = await bootstrap_global_admin(bootstrap_config)

    # Then nothing is created or changed, and an error names the colliding field
    reloaded = await Developer.get(id=existing.id)
    error_records = [record for record in caplog.records if record.levelno == logging.ERROR]
    assert outcome == BootstrapAdminOutcome.COLLISION
    assert await Developer.all().count() == count_before
    assert reloaded.is_global_admin is False
    assert reloaded.hashed_api_key == "stored-hash"
    assert len(error_records) == 1
    assert error_records[0].collision_fields == [field]  # type: ignore[attr-defined]
    assert error_records[0].database_id == str(existing.id)  # type: ignore[attr-defined]


async def test_concurrent_bootstraps_create_one_admin(
    bootstrap_config: BootstrapAdminSettings,
) -> None:
    """Verify concurrent startups create exactly one global admin."""
    # Given several servers starting at once against an empty database

    # When each runs the bootstrap concurrently
    outcomes = await asyncio.gather(*(bootstrap_global_admin(bootstrap_config) for _ in range(3)))

    # Then exactly one creates the admin and the others see it
    assert outcomes.count(BootstrapAdminOutcome.CREATED) == 1
    assert outcomes.count(BootstrapAdminOutcome.ADMIN_EXISTS) == 2
    assert await Developer.filter(username=USERNAME).count() == 1


async def test_key_never_logged_or_printed(
    bootstrap_config: BootstrapAdminSettings,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify the supplied key never reaches stdout, stderr, or a log record."""
    # Given an enabled bootstrap config

    # When the bootstrap creates the admin with debug logging on
    with caplog.at_level(logging.DEBUG):
        outcome = await bootstrap_global_admin(bootstrap_config)
    captured = capsys.readouterr()

    # Then the key appears nowhere
    assert outcome == BootstrapAdminOutcome.CREATED
    assert KEY not in captured.out
    assert KEY not in captured.err
    assert caplog.records
    for record in caplog.records:
        assert KEY not in record.getMessage()
        assert not any(KEY in str(value) for value in record.__dict__.values())
