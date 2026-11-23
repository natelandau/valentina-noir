"""Integration tests for the developer admin CLI command bodies."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import click
import pytest
from click.testing import CliRunner
from redis.asyncio import Redis
from redis.exceptions import RedisError

from vapi.cli.developer import _create_developer, _list_developers, _new_developer_key, new_key
from vapi.config import settings
from vapi.config.base import RedisSettings
from vapi.db.sql_models.developer import Developer
from vapi.domain.services.developer_svc import DeveloperService
from vapi.lib.crypt import hmac_sha256_hex
from vapi.lib.stores import get_authentication_generation
from vapi.server.stores import RedisStore, store_namespace

if TYPE_CHECKING:
    from collections.abc import Callable

pytestmark = pytest.mark.anyio


class TestCreateDeveloper:
    """Integration tests for _create_developer."""

    async def test_creates_new_developer_with_api_key(
        self, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
    ) -> None:
        """Verify a brand-new developer is created and issued an API key."""
        # Given: no developer with this identity exists

        # When: creating a developer
        await _create_developer(email="brand@new.com", username="brand-new", global_admin=False)

        # Then: the key is printed to stdout and never attached to a log record
        assert "API key: " in capsys.readouterr().out
        assert not any(hasattr(record, "api_key") for record in caplog.records)

        # Then: the developer exists with a hashed API key stored
        dev = await Developer.get_or_none(email="brand@new.com")
        assert dev is not None
        assert dev.username == "brand-new"
        assert dev.hashed_api_key is not None

    @pytest.mark.parametrize(
        ("archived", "requested_identity", "collision_field"),
        [
            pytest.param(
                False,
                {"email": "taken@example.com", "username": "different-user"},
                "email",
                id="active-email",
            ),
            pytest.param(
                False,
                {"email": "different@example.com", "username": "taken-user"},
                "username",
                id="active-username",
            ),
            pytest.param(
                True,
                {"email": "taken@example.com", "username": "different-user"},
                "email",
                id="archived-email",
            ),
            pytest.param(
                True,
                {"email": "different@example.com", "username": "taken-user"},
                "username",
                id="archived-username",
            ),
            pytest.param(
                False,
                {"email": "different@example.com", "username": "Taken-User"},
                "username",
                id="mixed-case-username",
            ),
        ],
    )
    async def test_skips_when_identity_already_taken(
        self,
        caplog: pytest.LogCaptureFixture,
        developer_factory: Callable[..., Any],
        archived: bool,
        requested_identity: dict[str, str],
        collision_field: str,
    ) -> None:
        """Verify a taken email or username, on an archived row or in another case, is skipped."""
        # Given: an existing developer owns the email and username
        existing = await developer_factory(
            email="taken@example.com", username="taken-user", is_archived=archived
        )
        before = await Developer.all().count()

        # When: creating a developer that reuses one of them
        with caplog.at_level(logging.INFO, logger="vapi"):
            await _create_developer(**requested_identity, global_admin=False)

        # Then: no new developer is created, no abort is raised, and the collision is logged
        skip_records = [record for record in caplog.records if hasattr(record, "collision_fields")]
        assert await Developer.all().count() == before
        assert len(skip_records) == 1
        assert skip_records[0].collision_fields == [collision_field]  # type: ignore[attr-defined]
        assert skip_records[0].database_id == str(existing.id)  # type: ignore[attr-defined]


class TestListDevelopers:
    """Integration tests for _list_developers."""

    async def test_lists_developer_with_company_permission(
        self,
        capsys: pytest.CaptureFixture[str],
        developer_factory,
        company_factory,
        developer_company_permission_factory,
    ) -> None:
        """Verify a developer's company permission is rendered in the listing."""
        # Given: a developer with a company permission
        from vapi.constants import CompanyPermission

        company = await company_factory(name="Acme Co")
        developer = await developer_factory(email="lister@example.com", username="lister")
        await developer_company_permission_factory(
            developer=developer, company=company, permission=CompanyPermission.ADMIN
        )

        # When: listing developers
        await _list_developers()

        # Then: the company name appears in the output
        output = capsys.readouterr().out
        assert "Acme Co" in output


class TestNewDeveloperKey:
    """Integration tests for _new_developer_key."""

    @pytest.fixture(autouse=True)
    def use_test_redis(self, redis: Redis, monkeypatch: pytest.MonkeyPatch) -> None:
        """Point the command's own Redis client at the test server, as a fresh client each call."""
        connection_kwargs = redis.connection_pool.connection_kwargs
        monkeypatch.setattr(RedisSettings, "get_client", lambda _self: Redis(**connection_kwargs))

    async def test_prints_new_key_and_replaces_old(
        self,
        capsys: pytest.CaptureFixture[str],
        caplog: pytest.LogCaptureFixture,
        developer_factory: Callable[..., Any],
    ) -> None:
        """Verify rotation prints the new key once, stores its fingerprint, and keeps it out of logs."""
        # Given: a developer holding an API key
        developer = await developer_factory()
        await DeveloperService().generate_api_key(developer)
        old_fingerprint = developer.api_key_fingerprint

        # When: rotating the key from the command line
        with caplog.at_level(logging.DEBUG):
            await _new_developer_key(username=developer.username, email=None)

        # Then: the printed key matches the stored fingerprint and replaces the old one
        output = capsys.readouterr().out
        assert "API key: " in output
        new_key_value = output.split("API key: ", 1)[1].strip()
        await developer.refresh_from_db()
        assert developer.api_key_fingerprint != old_fingerprint
        assert developer.api_key_fingerprint == hmac_sha256_hex(new_key_value)
        assert not any(new_key_value in record.getMessage() for record in caplog.records)
        assert not any(new_key_value in str(vars(record)) for record in caplog.records)

    async def test_evicts_old_key_from_auth_cache(
        self, developer_factory: Callable[..., Any]
    ) -> None:
        """Verify the replaced key leaves the authentication cache at once."""
        # Given: a developer whose old key fingerprint is cached
        developer = await developer_factory()
        await DeveloperService().generate_api_key(developer)
        old_fingerprint = developer.api_key_fingerprint
        redis = settings.redis.get_client()
        store = RedisStore(
            redis, namespace=store_namespace(settings.stores.authentication_cache_key)
        )
        try:
            await store.set(old_fingerprint, "cached", expires_in=60)

            # When: rotating the key
            await _new_developer_key(username=developer.username, email=None)

            # Then: the old fingerprint is no longer cached and its generation was bumped
            assert not await store.exists(old_fingerprint)
            assert (
                await get_authentication_generation(store=store, fingerprint=old_fingerprint)
                is not None
            )
        finally:
            await redis.aclose()

    async def test_unknown_developer_aborts(self, caplog: pytest.LogCaptureFixture) -> None:
        """Verify an unknown username aborts and names the username in the error log."""
        # Given: no active developer with this username

        # When: rotating the key of an unknown developer
        with caplog.at_level(logging.ERROR), pytest.raises(click.Abort):
            await _new_developer_key(username="nobody-here", email=None)

        # Then: it aborts and the log names the username
        assert any("nobody-here" in str(vars(record)) for record in caplog.records)

    @pytest.mark.parametrize(
        "identifiers",
        [
            {"username": None, "email": "first-admin@example.com"},
            {"username": "First-Admin", "email": None},
        ],
        ids=["email", "mixed-case-username"],
    )
    async def test_finds_developer_by_identifier(
        self,
        capsys: pytest.CaptureFixture[str],
        developer_factory: Callable[..., Any],
        identifiers: dict[str, str | None],
    ) -> None:
        """Verify the email and a differently cased username both rotate the matching key."""
        # Given: a developer holding an API key
        developer = await developer_factory(username="first-admin", email="first-admin@example.com")
        await DeveloperService().generate_api_key(developer)
        old_fingerprint = developer.api_key_fingerprint

        # When: rotating by that identifier
        await _new_developer_key(**identifiers)

        # Then: the stored key changed and a key was printed
        await developer.refresh_from_db()
        assert developer.api_key_fingerprint != old_fingerprint
        assert "API key: " in capsys.readouterr().out

    async def test_eviction_failure_still_prints_key_and_aborts(
        self,
        capsys: pytest.CaptureFixture[str],
        caplog: pytest.LogCaptureFixture,
        developer_factory: Callable[..., Any],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Verify a Redis failure during eviction still shows the stored key, then aborts."""
        # Given: a developer, and an authentication cache that fails on eviction
        developer = await developer_factory()
        await DeveloperService().generate_api_key(developer)

        async def fail_eviction(*_args: object, **_kwargs: object) -> None:
            msg = f"connection refused at {settings.redis.url}"
            raise RedisError(msg)

        monkeypatch.setattr("vapi.cli.developer.evict_authentication_cache", fail_eviction)

        # When: rotating the key
        with caplog.at_level(logging.DEBUG), pytest.raises(click.Abort):
            await _new_developer_key(username=developer.username, email=None)

        # Then: the printed key matches the stored one and logs hold neither key nor Redis URL
        new_key_value = capsys.readouterr().out.split("API key: ", 1)[1].strip()
        await developer.refresh_from_db()
        assert developer.api_key_fingerprint == hmac_sha256_hex(new_key_value)
        logged = " ".join(f"{record.getMessage()} {vars(record)}" for record in caplog.records)
        assert str(developer.id) in logged
        assert new_key_value not in logged
        assert settings.redis.url not in logged

    @pytest.mark.parametrize(
        "arguments",
        [[], ["--username", "a", "--email", "a@example.com"]],
        ids=["neither", "both"],
    )
    def test_requires_exactly_one_identifier(self, arguments: list[str]) -> None:
        """Verify the command rejects zero or two identifiers with a usage error."""
        # Given: a CLI runner

        # When: invoking with neither or both identifiers
        result = CliRunner().invoke(new_key, arguments)

        # Then: it exits with a usage error
        assert result.exit_code == 2
