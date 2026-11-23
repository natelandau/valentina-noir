"""Create the first global admin at startup from an operator-supplied API key.

An operator sets the bootstrap admin settings on a cold start so the API never has to print
a key. Once an active global admin exists, the settings are ignored.
"""

import logging
from enum import StrEnum
from typing import Final

from tortoise.transactions import in_transaction

from vapi.config.base import BootstrapAdminSettings
from vapi.db.sql_models.developer import Developer
from vapi.domain.services.developer_svc import DeveloperService, find_identity_collisions

logger = logging.getLogger("vapi")

# Serializes bootstraps from API instances starting at once against the same database
BOOTSTRAP_ADMIN_LOCK_ID: Final[int] = 0x76617069_61646D6E

_LOG_COMPONENT: Final[str] = "bootstrap"


class BootstrapAdminOutcome(StrEnum):
    """What a startup bootstrap did, so callers and tests can tell the paths apart."""

    DISABLED = "disabled"
    ADMIN_EXISTS = "admin_exists"
    COLLISION = "collision"
    CREATED = "created"


async def bootstrap_global_admin(config: BootstrapAdminSettings) -> BootstrapAdminOutcome:
    """Create the configured global admin when the database has no active one.

    Call at startup so a fresh deployment gets a global admin whose key the operator already
    holds. Existing developers are never changed: an active global admin, or a developer that
    owns the configured username or email, stops the bootstrap.

    Args:
        config: The operator's bootstrap admin settings.

    Returns:
        BootstrapAdminOutcome: Which path the bootstrap took.

    Raises:
        ValueError: If the config is enabled without a username or email, which settings
            validation rejects, so only a config built without validation reaches it.
    """
    if not config.is_enabled:
        return BootstrapAdminOutcome.DISABLED
    if config.username is None or config.email is None:
        msg = (
            "The bootstrap admin is enabled but has no username or email, "
            f"got username={config.username!r} and email={config.email!r}"
        )
        raise ValueError(msg)

    async with in_transaction() as connection:
        # Released at commit or rollback, so a crashed startup never holds it
        await connection.execute_query(
            "SELECT pg_advisory_xact_lock($1)", [BOOTSTRAP_ADMIN_LOCK_ID]
        )

        if await Developer.filter(is_global_admin=True, is_archived=False).exists():
            logger.warning(
                "An active global admin exists, so the bootstrap admin settings are ignored "
                "and can be deleted",
                extra={"component": _LOG_COMPONENT},
            )
            return BootstrapAdminOutcome.ADMIN_EXISTS

        collisions = await find_identity_collisions(username=config.username, email=config.email)
        for collision in collisions:
            logger.error(
                "The bootstrap admin was not created because an existing developer "
                "already uses its %s",
                " and ".join(collision.collision_fields),
                extra={
                    "component": _LOG_COMPONENT,
                    "collision_fields": collision.collision_fields,
                    "database_id": str(collision.developer.id),
                },
            )
        if collisions:
            return BootstrapAdminOutcome.COLLISION

        developer = await Developer.create(
            username=config.username, email=config.email, is_global_admin=True
        )
        await DeveloperService().store_api_key(
            developer=developer, api_key=config.resolved_api_key()
        )

    logger.info(
        "Created the bootstrap global admin",
        extra={
            "component": _LOG_COMPONENT,
            "database_id": str(developer.id),
            "username": developer.username,
            "email": developer.email,
        },
    )
    return BootstrapAdminOutcome.CREATED
