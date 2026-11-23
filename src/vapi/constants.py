"""Constants."""

from enum import IntEnum, StrEnum
from pathlib import Path
from typing import Final

PROJECT_ROOT_PATH: Final[Path] = Path(__file__).parents[2].absolute()
MODULE_ROOT_PATH: Final[Path] = Path(__file__).parent.absolute()
ENVAR_PREFIX: Final[str] = "VAPI_"
BOOTSTRAP_ADMIN_API_KEY_MIN_LENGTH: Final[int] = 32
USERNAME_MAX_LENGTH: Final[int] = 50
EMAIL_MAX_LENGTH: Final[int] = 255
MAX_NUM_DICE: Final[int] = 100  # maximum number of dice that can be rolled in a pool
MAX_DICE_ROLL_TRAITS: Final[int] = 20
MAX_DICE_ROLL_COMMENT_LENGTH: Final[int] = 2000
# Free text and URLs in request bodies; list pages return many rows of each, so a
# single field must stay far below the request body cap.
MAX_LONG_TEXT_LENGTH: Final[int] = 20_000
MAX_URL_LENGTH: Final[int] = 2048
MAX_PROVIDER_TOKEN_LENGTH: Final[int] = 16_384  # provider ID and access tokens are a few KB
MAX_DICTIONARY_SYNONYMS: Final[int] = 50
# Game-range caps on request integers that land in 32-bit columns. Ancient vampires reach
# many millennia; generation runs from Caine (1st) to thin-bloods (16th); trait values
# share the custom trait max_value cap.
MAX_CHARACTER_AGE: Final[int] = 100_000
MIN_VAMPIRE_GENERATION: Final[int] = 1
MAX_VAMPIRE_GENERATION: Final[int] = 16
MAX_TRAIT_VALUE: Final[int] = 100
MAX_EXTRA_HEALTH_LEVELS: Final[int] = 20
MAX_PAGINATION_OFFSET: Final[int] = 100_000
MAX_PAGE_LIMIT: Final[int] = 100
MAX_STATISTICS_TOP_TRAITS: Final[int] = 50
URL_ROOT_PATH: Final[str] = "/api/v1"
DOCS_URL: Final[str] = "https://docs.valentina-noir.com"
AUTH_HEADER_KEY: Final[str] = "X-API-KEY"
ON_BEHALF_OF_HEADER_KEY: Final[str] = "On-Behalf-Of"
EXCLUDE_FROM_RATE_LIMIT_KEY: Final[str] = "exclude_from_rate_limit"
# Route opt flag for responses that carry a secret (a freshly minted API key): the idempotency
# cache never stores them and request logging masks their body.
SENSITIVE_RESPONSE_OPT_KEY: Final[str] = "sensitive_response"
# Route opt flag for a write that skips the post-write hook: no audit entry, cache flush, or
# company timestamp bump.
SKIP_POST_DATA_UPDATE_OPT_KEY: Final[str] = "skip_post_data_update"
# Lowercase request body keys whose values are credentials (e.g. identity-provider tokens on
# identify and link). Request logging and audit logging both mask them, matching case-insensitively.
SENSITIVE_BODY_KEYS: Final[frozenset[str]] = frozenset(
    {"token", "id_token", "access_token", "api_key", "password", "secret"}
)
COOL_POINT_VALUE: Final[int] = 10
MAX_EXPERIENCE_GRANT: Final[int] = 10_000  # max XP or CP amount per add/remove request
MAX_INT_FIELD_VALUE: Final[int] = 2_147_483_647  # upper bound of a 32-bit IntField column
MAX_BULK_TRAIT_ASSIGN: Final[int] = 200
# Max page size for reference/catalog list endpoints; higher than the standard 100 cap so a
# whole bounded catalog (e.g. all blueprint traits) can be fetched in a single request.
REFERENCE_MAX_LIMIT: Final[int] = 1000
MAX_DANGER: Final[int] = 5
MAX_DESPERATION: Final[int] = 5
IGNORE_RATE_LIMIT_HEADER_KEY: Final[str] = "X-Testing-Ignore-Rate-Limit"
IDEMPOTENCY_KEY_HEADER: Final[str] = "Idempotency-Key"
IDEMPOTENCY_KEY_MAX_LENGTH: Final[int] = 255
IDEMPOTENCY_TTL_SECONDS: Final[int] = 3600  # 1 hour
# Safety net for the in-flight marker if a worker dies before removing it
IDEMPOTENCY_IN_FLIGHT_TTL_SECONDS: Final[int] = 60
IDEMPOTENCY_IN_PROGRESS_CODE: Final[str] = "IDEMPOTENCY_IN_PROGRESS"
# The in-flight TTL is a worst-case bound; most duplicates finish within a second
IDEMPOTENCY_IN_PROGRESS_RETRY_AFTER_SECONDS: Final[int] = 1
IDEMPOTENCY_MAX_CACHED_BODY_BYTES: Final[int] = 1024 * 1024  # 1 MB
# Request structs ignore unknown keys, so a body can be far larger than the fields an
# endpoint accepts. Cap what each audit row keeps; the budget fits every legitimate DTO.
AUDIT_MAX_BODY_BYTES: Final[int] = 65_536
TEMPORARY_CHARACTER_RETENTION_HOURS: Final[int] = 24
CHARGEN_SESSION_RETENTION_HOURS: Final[int] = 24
REQUEST_ID_HEADER: Final[str] = "X-Request-Id"
DEFAULT_CHARACTER_AUTGEN_XP_COST: Final[int] = 10
DEFAULT_CHARACTER_AUTGEN_NUM_CHOICES: Final[int] = 3
SPECIALTY_XP_COST: Final[int] = 3
SPECIALTY_MIN_RATING: Final[int] = 4
SPECIALTY_FAVORED_MIN_RATING: Final[int] = 3
DEFAULT_CUSTOM_FLAW_XP_COST: Final[int] = 2
CUSTOM_FLAW_MAX_VALUE: Final[int] = 5
CUSTOM_TRAIT_STARTING_VALUE: Final[int] = 1
AWS_ONE_YEAR_CACHE_HEADER: Final[str] = "public, max-age=31536000, immutable"
AWS_ONE_DAY_CACHE_HEADER: Final[str] = "public, max-age=86400"
AWS_ONE_HOUR_CACHE_HEADER: Final[str] = "public, max-age=3600"
BACKUP_S3_PREFIX: Final[str] = "db_backups/"

# Image formats accepted for asset and avatar uploads. Maps the Pillow format name to the
# canonical MIME type we store and serve; the client-declared MIME type is discarded in
# favor of the format detected from the bytes. Uploads of any other type are rejected.
ALLOWED_IMAGE_UPLOAD_FORMATS: Final[dict[str, str]] = {
    "PNG": "image/png",
    "JPEG": "image/jpeg",
    "GIF": "image/gif",
    "WEBP": "image/webp",
}

# MIME types safe to serve with an inline Content-Disposition. Anything not in this set is
# served as an attachment so untrusted bytes can never render/execute in the browser.
INLINE_SAFE_MIME_TYPES: Final[frozenset[str]] = frozenset(ALLOWED_IMAGE_UPLOAD_FORMATS.values())
RECOUP_XP_SESSION_LENGTH: Final[int] = (
    3600  # seconds (1 hour); used for WITHIN_SESSION recoup floor TTL
)

# Keys into scope["state"], the per-request scratch space Litestar carries through the
# entire request. Defined as shared constants so writer and reader agree on the key
# rather than duplicating a string literal.
IDEMPOTENCY_KEY_STATE_KEY: Final[str] = "idempotency_key"
REQUEST_ID_STATE_KEY: Final[str] = "request_id"
ERROR_DETAIL_STATE_KEY: Final[str] = "error_detail"
ERROR_TYPE_STATE_KEY: Final[str] = "error_type"
INVALID_PARAMETERS_STATE_KEY: Final[str] = "invalid_parameters"

# Authoritative catalog of fields that may appear on the single per-request log line;
# a deployment enables a subset via VAPI_LOG__LOG_FIELDS. Add or remove a loggable field here;
# the value names that source, and the middleware owns how it is fetched.
LOG_FIELD_TARGETS: Final[dict[str, str]] = {
    "path": "request",
    "method": "request",
    "query": "request",
    "path_params": "request",
    "client": "request",
    "content_type": "request",
    "scheme": "request",
    "cookies": "request",
    "request_body": "request",
    "request_headers": "request",
    "status_code": "response",
    "response_body": "response",
    "response_headers": "response",
    "duration_ms": "synthetic",
    "request_id": "scope",
    "developer_id": "scope",
    "operation_id": "scope",
    "idempotency_key": "scope",
    "acting_user_id": "scope",
    "error_detail": "scope",
    "error_type": "scope",
    "invalid_parameters": "scope",
}
LOG_FIELDS_CATALOG: Final[frozenset[str]] = frozenset(LOG_FIELD_TARGETS)


class BlueprintTraitOrderBy(StrEnum):
    """Trait sort."""

    NAME = "NAME"
    SHEET = "SHEET"


class CharacterClass(StrEnum):
    """Character class."""

    VAMPIRE = "VAMPIRE"
    WEREWOLF = "WEREWOLF"
    MAGE = "MAGE"
    HUNTER = "HUNTER"
    GHOUL = "GHOUL"
    MORTAL = "MORTAL"


class CharacterStatus(StrEnum):
    """Character status."""

    ALIVE = "ALIVE"
    DEAD = "DEAD"


class CharacterType(StrEnum):
    """Character type."""

    PLAYER = "PLAYER"
    NPC = "NPC"
    STORYTELLER = "STORYTELLER"


class CompanyPermission(StrEnum):
    """Application permissions."""

    USER = "USER"
    ADMIN = "ADMIN"
    OWNER = "OWNER"
    REVOKE = "REVOKE"


class DiceSize(IntEnum):
    """Dice size."""

    D4 = 4
    D6 = 6
    D8 = 8
    D10 = 10
    D20 = 20
    D100 = 100


class DictionarySourceType(StrEnum):
    """Source types for seeded dictionary terms."""

    TRAIT = "trait"
    CLAN = "clan"
    TRIBE = "tribe"
    AUSPICE = "auspice"
    TRAIT_SUBCATEGORY = "trait_subcategory"


class GameVersion(StrEnum):
    """Game version."""

    V4 = "V4"
    V5 = "V5"


class InventoryItemType(StrEnum):
    """Inventory item type."""

    BOOK = "BOOK"
    CONSUMABLE = "CONSUMABLE"
    ENCHANTED = "ENCHANTED"
    EQUIPMENT = "EQUIPMENT"
    OTHER = "OTHER"
    WEAPON = "WEAPON"


class LogLevel(StrEnum):
    """Log level."""

    TRACE = "TRACE"
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class PermissionsFreeTraitChanges(StrEnum):
    """Permissions for updating character trait values."""

    UNRESTRICTED = "UNRESTRICTED"  # Default
    WITHIN_24_HOURS = "WITHIN_24_HOURS"
    STORYTELLER = "STORYTELLER"


class PermissionsGrantXP(StrEnum):
    """Permissions for adding xp to a character."""

    UNRESTRICTED = "UNRESTRICTED"  # Default
    PLAYER = "PLAYER"
    STORYTELLER = "STORYTELLER"


class PermissionManageCampaign(StrEnum):
    """Permissions for managing a campaign."""

    UNRESTRICTED = "UNRESTRICTED"  # Default
    STORYTELLER = "STORYTELLER"


class PermissionManageNPC(StrEnum):
    """Permissions for managing NPC characters."""

    UNRESTRICTED = "UNRESTRICTED"  # Default
    STORYTELLER = "STORYTELLER"


class RollResultType(StrEnum):
    """Enum for results of a roll."""

    SUCCESS = "SUCCESS"
    FAILURE = "FAILURE"
    BOTCH = "BOTCH"
    CRITICAL = "CRITICAL"
    OTHER = "OTHER"


class SpecialtyRules(StrEnum):
    """How a company decides which traits may take specialties and what they cost.

    FIXED_COST: any ability rated 1 or higher; each specialty costs SPECIALTY_XP_COST.
    RATING_BASED: attributes and abilities rated SPECIALTY_MIN_RATING or higher (abilities
        favored by the character's concept at SPECIALTY_FAVORED_MIN_RATING); the first
        specialty on a trait is free and each further one costs the trait's current rating.

    Costs apply only when the company enables specialty_xp_cost_enabled, and are paid in
    the currency the request names.
    """

    FIXED_COST = "FIXED_COST"
    RATING_BASED = "RATING_BASED"


class SpecialtyType(StrEnum):
    """Specialty type."""

    ACTION = "ACTION"
    OTHER = "OTHER"
    PASSIVE = "PASSIVE"
    RITUAL = "RITUAL"
    SPELL = "SPELL"


class PermissionsRecoupXP(StrEnum):
    """Permissions for lowering a character trait value using the XP currency."""

    UNRESTRICTED = "UNRESTRICTED"
    DENIED = "DENIED"  # Default
    WITHIN_SESSION = "WITHIN_SESSION"


class TraitModifyCurrency(StrEnum):
    """Currency options for modifying trait values."""

    NO_COST = "NO_COST"
    XP = "XP"
    STARTING_POINTS = "STARTING_POINTS"


class TrackerType(StrEnum):
    """Kind of in-play tracker. `DAMAGE` is the character health track; no trait uses it."""

    COUNTER = "COUNTER"
    DAMAGE = "DAMAGE"
    STAINS = "STAINS"


class TrackerAction(StrEnum):
    """Action applied to a tracker."""

    SPEND = "spend"
    GAIN = "gain"
    DAMAGE = "damage"
    HEAL = "heal"
    ADD_STAIN = "add_stain"
    REMOVE_STAIN = "remove_stain"
    RESET = "reset"


class IdentityProvider(StrEnum):
    """Third-party identity providers supported by the identify endpoint."""

    APPLE = "apple"
    GOOGLE = "google"
    DISCORD = "discord"
    GITHUB = "github"


# Single source of truth mapping each provider to the User JSON column storing its profile.
# Consumers derive the `<provider>_id` lookup keys and the column set from this, so adding a
# provider only requires updating IdentityProvider and this map.
PROVIDER_PROFILE_FIELDS: dict[IdentityProvider, str] = {
    IdentityProvider.APPLE: "apple_profile",
    IdentityProvider.GOOGLE: "google_profile",
    IdentityProvider.DISCORD: "discord_profile",
    IdentityProvider.GITHUB: "github_profile",
}


class UserRole(StrEnum):
    """User role."""

    ADMIN = "ADMIN"
    STORYTELLER = "STORYTELLER"
    PLAYER = "PLAYER"
    UNAPPROVED = "UNAPPROVED"
    DEACTIVATED = "DEACTIVATED"


class WerewolfRenown(StrEnum):
    """Werewolf renown."""

    GLORY = "GLORY"
    HONOR = "HONOR"
    WISDOM = "WISDOM"


class HunterEdgeType(StrEnum):
    """Hunter edge type."""

    ASSETS = "ASSETS"
    APTITUDES = "APTITUDES"
    ENDOWMENTS = "ENDOWMENTS"


class HunterCreed(StrEnum):
    """Hunter creed."""

    ENTREPRENEURIAL = "ENTREPRENEURIAL"
    FAITHFUL = "FAITHFUL"
    INQUISITIVE = "INQUISITIVE"
    MARTIAL = "MARTIAL"
    UNDERGROUND = "UNDERGROUND"


class AssetType(StrEnum):
    """Asset type."""

    IMAGE = "image"
    TEXT = "text"
    AUDIO = "audio"
    VIDEO = "video"
    DOCUMENT = "document"
    ARCHIVE = "archive"
    OTHER = "other"


class AuditOperation(StrEnum):
    """Audit log operation type."""

    CREATE = "CREATE"
    UPDATE = "UPDATE"
    DELETE = "DELETE"


class AuditEntityType(StrEnum):
    """Audit log entity type."""

    ASSET = "ASSET"
    BOOK = "BOOK"
    CAMPAIGN = "CAMPAIGN"
    CHAPTER = "CHAPTER"
    CHARACTER = "CHARACTER"
    CHARACTER_HEALTH = "CHARACTER_HEALTH"
    CHARACTER_INVENTORY = "CHARACTER_INVENTORY"
    CHARACTER_TRAIT = "CHARACTER_TRAIT"
    CHARACTER_TRAIT_SPECIALTY = "CHARACTER_TRAIT_SPECIALTY"
    CHARGEN_SESSION = "CHARGEN_SESSION"
    COMPANY = "COMPANY"
    DEVELOPER = "DEVELOPER"
    DICTIONARY_TERM = "DICTIONARY_TERM"
    EXPERIENCE = "EXPERIENCE"
    NOTE = "NOTE"
    QUICKROLL = "QUICKROLL"
    USER = "USER"
