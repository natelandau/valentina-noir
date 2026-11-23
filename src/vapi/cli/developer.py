"""Admin CLI."""

import logging
from collections import defaultdict
from typing import TYPE_CHECKING

import click
from redis.exceptions import RedisError
from rich.console import Console

from vapi.cli.lib.runner import run_with_tortoise
from vapi.config import settings
from vapi.db.sql_models.developer import Developer, DeveloperCompanyPermission
from vapi.domain.services.developer_svc import DeveloperService, find_identity_collisions
from vapi.lib.exceptions import NotFoundError
from vapi.lib.stores import evict_authentication_cache
from vapi.server.stores import RedisStore, store_namespace

if TYPE_CHECKING:
    from uuid import UUID

console = Console()

logger = logging.getLogger("vapi")


@click.group(name="developer", invoke_without_command=False, help="api-user commands")
def developer_group() -> None:
    """Group the admin commands for creating, listing, and deleting developer accounts."""


async def _create_developer(*, email: str, username: str, global_admin: bool) -> None:
    """Create a developer account and print its one-time API key.

    Args:
        email: Email of the developer.
        username: Username of the developer.
        global_admin: Whether the developer is a global admin.
    """
    collisions = await find_identity_collisions(username=username, email=email)
    # The username and the email can each belong to a different developer
    for collision in collisions:
        logger.info(
            "Developer already exists, skipping creation",
            extra={
                "email": email,
                "username": username,
                "collision_fields": collision.collision_fields,
                "database_id": str(collision.developer.id),
                "is_archived": collision.developer.is_archived,
                "is_global_admin": collision.developer.is_global_admin,
                "component": "cli",
                "command": "developer create",
            },
        )
    if collisions:
        return

    try:
        new_developer = await Developer.create(
            email=email,
            username=username,
            is_global_admin=global_admin,
        )
    except Exception as e:
        logger.exception(
            "Error creating Developer",
            extra={"error": e, "component": "cli", "command": "developer create"},
        )
        raise click.Abort from e

    api_key = await DeveloperService().generate_api_key(new_developer)

    logger.info(
        "Developer created. Save the API key as it will not be displayed again.",
        extra={
            "database_id": str(new_developer.id),
            "email": new_developer.email,
            "username": new_developer.username,
            "is_global_admin": new_developer.is_global_admin,
            "component": "cli",
            "command": "developer create",
        },
    )
    # Print rather than log so the key never reaches log files or the server-log endpoints
    click.echo(f"API key: {api_key}")


@developer_group.command(name="create", help="Create a Developer")
@click.option(
    "--email",
    "-e",
    help="Email of the user",
    type=click.STRING,
    required=True,
    show_default=False,
)
@click.option(
    "--username",
    "-n",
    help="Username of the user",
    type=click.STRING,
    required=True,
    show_default=False,
)
@click.option("--global-admin", flag_value=True, help="Is this user a global admin")
def developer(
    *,
    email: str,
    username: str,
    global_admin: bool,
) -> None:
    """Create a Developer."""
    run_with_tortoise(_create_developer(email=email, username=username, global_admin=global_admin))


async def _list_developers() -> None:
    """Print every developer with its company permissions."""
    developers = await Developer.all()

    # Load every developer's permissions in one query instead of one per developer.
    perms_by_developer: dict[UUID, list[DeveloperCompanyPermission]] = defaultdict(list)
    if developers:
        permissions = await DeveloperCompanyPermission.filter(
            developer_id__in=[dev.id for dev in developers]
        ).prefetch_related("company")
        for perm in permissions:
            perms_by_developer[perm.developer_id].append(perm)  # ty:ignore[missing-attribute]

    console.rule("Developers")
    for dev in developers:
        company_perms = [
            f"{perm.company.name}:{perm.permission}" for perm in perms_by_developer[dev.id]
        ]
        console.print(f"[underline]id:          {dev.id}")
        console.print(f"Username:    {dev.username}")
        console.print(f"Email:       {dev.email}")
        console.print(f"Is archived: {dev.is_archived}")
        console.print(f"Is admin:    {dev.is_global_admin}")
        console.print(f"Company permissions: {company_perms}")
        console.print()


@developer_group.command(name="list", help="List all Developers")
def list_developers() -> None:
    """List all Developers."""
    run_with_tortoise(_list_developers())


async def _delete_developer(database_id: str) -> None:
    """Delete a developer by database id.

    Args:
        database_id: The primary key of the developer to delete.
    """
    dev = await Developer.filter(id=database_id).first()
    if not dev:
        click.echo(f"Developer with ID '{database_id}' not found")
        raise click.Abort

    await dev.delete()

    console.rule("Developer deleted")
    console.print(f"ID: {dev.id}")
    console.print(f"Username: {dev.username}")
    console.print(f"Email: {dev.email}")


@developer_group.command(name="delete", help="Delete a Developer")
@click.argument("database_id")
def delete_developer(database_id: str) -> None:
    """Delete a Developer."""
    run_with_tortoise(_delete_developer(database_id))


async def _new_developer_key(*, username: str | None, email: str | None) -> None:
    """Replace a developer's API key and print the new one.

    Use to recover access when a key is lost. The old key stops authenticating at once
    because its authentication cache entry is evicted.

    Args:
        username: Username of the active developer, when looking up by username.
        email: Email of the active developer, when looking up by email.

    Raises:
        click.Abort: If no active developer matches.
    """
    lookup = (
        {"username": Developer.normalize_username(username)}
        if username
        else {"email": (email or "").strip()}
    )
    developer_record = await Developer.filter(is_archived=False, **lookup).first()
    if developer_record is None:
        logger.error(
            "No active developer found",
            extra={"lookup": lookup, "component": "cli", "command": "developer new-key"},
        )
        raise click.Abort

    try:
        api_key, previous_fingerprint = await DeveloperService().rotate_api_key(developer_record)
    except NotFoundError as e:
        logger.error(  # noqa: TRY400
            "The developer was archived or deleted before its key could be replaced",
            extra={
                "database_id": str(developer_record.id),
                "component": "cli",
                "command": "developer new-key",
            },
        )
        raise click.Abort from e

    logger.info(
        "API key replaced. Save the API key as it will not be displayed again.",
        extra={
            "database_id": str(developer_record.id),
            "username": developer_record.username,
            "component": "cli",
            "command": "developer new-key",
        },
    )
    # Print rather than log so the key never reaches log files or the server-log endpoints.
    # Print before evicting: the new key is only stored hashed, so an eviction failure
    # must not leave the operator without it.
    click.echo(f"API key: {api_key}")

    if previous_fingerprint:
        redis_client = settings.redis.get_client()
        try:
            store = RedisStore(
                redis_client, namespace=store_namespace(settings.stores.authentication_cache_key)
            )
            await evict_authentication_cache(store=store, fingerprint=previous_fingerprint)
        except RedisError as e:
            # Log the error class only: the Redis URL in the exception text carries the password
            logger.error(  # noqa: TRY400
                "Could not evict the replaced API key from the authentication cache. "
                "The old key can stay valid for up to %s seconds.",
                settings.stores.ttl,
                extra={
                    "database_id": str(developer_record.id),
                    "error_type": type(e).__name__,
                    "component": "cli",
                    "command": "developer new-key",
                },
            )
            raise click.Abort from e
        finally:
            await redis_client.aclose()


@developer_group.command(name="new-key", help="Replace a Developer's API key")
@click.option("--username", "-u", help="Username of the developer", type=click.STRING)
@click.option("--email", "-e", help="Email of the developer", type=click.STRING)
def new_key(*, username: str | None, email: str | None) -> None:
    """Replace a Developer's API key."""
    if bool(username) == bool(email):
        msg = "Pass exactly one of --username or --email."
        raise click.UsageError(msg)
    run_with_tortoise(_new_developer_key(username=username, email=email))
