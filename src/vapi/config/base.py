"""API application settings."""

import json
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    IPvAnyNetwork,
    PrivateAttr,
    SecretStr,
    computed_field,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from redis.asyncio import Redis

from vapi.constants import (
    AUTH_HEADER_KEY,
    BOOTSTRAP_ADMIN_API_KEY_MIN_LENGTH,
    EMAIL_MAX_LENGTH,
    ENVAR_PREFIX,
    IDEMPOTENCY_KEY_HEADER,
    LOG_FIELDS_CATALOG,
    MODULE_ROOT_PATH,
    ON_BEHALF_OF_HEADER_KEY,
    REQUEST_ID_HEADER,
    USERNAME_MAX_LENGTH,
    LogLevel,
)
from vapi.utils.strings import is_email_format, normalize_username, slugify


def get_secret(filename: str) -> str:
    """Get a secret from the secrets directory."""
    path = Path(f"secrets/{filename}").resolve()

    if not path.exists():
        msg = f"Secret file not found at path: {str(path)!r}"
        raise ValueError(msg)

    return path.read_text("utf-8").strip()


# Credit: https://github.com/Rapptz/discord.py/blob/master/discord/utils.py
def is_docker() -> bool:
    """Check if the current process is running in a Docker container."""
    cgroup_path = Path("/proc/self/cgroup")
    dockerenv_path = Path("/.dockerenv")

    if dockerenv_path.exists():
        return True

    if cgroup_path.is_file():
        with cgroup_path.open() as f:
            return any("docker" in line for line in f)

    return False


class SAQSettings(BaseModel):
    """SAQ settings."""

    use_server_lifespan: bool = Field(default=True)
    web_enabled: bool = Field(default=False)
    processes: int = Field(default=1)
    enabled: bool = Field(default=True)
    admin_username: str | None = Field(default=None)
    admin_password: str | None = Field(default=None)

    @model_validator(mode="after")
    def validate_web_credentials(self) -> Self:
        """Ensure admin credentials are set when the SAQ web UI is enabled."""
        if self.web_enabled and not (
            (self.admin_username or "").strip() and (self.admin_password or "").strip()
        ):
            msg = "SAQ admin_username and admin_password must be set when web_enabled is True"
            raise ValueError(msg)
        return self


class BackupSettings(BaseModel):
    """Database backup settings."""

    enabled: bool = Field(default=False)
    cron: str = Field(default="0 3 * * *")
    retain_daily: int = Field(default=7)
    retain_weekly: int = Field(default=4)
    retain_monthly: int = Field(default=6)
    retain_yearly: int = Field(default=2)


class RetentionSettings(BaseModel):
    """Data retention windows for the scheduled purge task."""

    archived_days: int = Field(default=30)
    audit_log_days: int = Field(default=365)


class AWSSettings(BaseModel):
    """AWS settings."""

    access_key_id: str | None = Field(default=None)
    secret_access_key: str | None = Field(default=None)
    s3_bucket_name: str | None = Field(default=None)
    cloudfront_origin_path: str | None = Field(default=None)
    cloudfront_url: str | None = Field(default=None)
    cloudfront_distribution_id: str | None = Field(default=None)
    endpoint_url: str | None = Field(default=None)


def parse_str_collection(value: str | list[str] | set[str] | None) -> list[str]:
    """Normalize a string collection given as comma-separated text, a JSON array, or a sequence.

    Pairs with the `NoDecode` annotation so list/set settings can be supplied as plain
    comma-separated env vars. pydantic-settings otherwise JSON-decodes collection fields, which
    breaks in container environments where shell quoting leaks literal quotes into the value
    (e.g. `'["a"]'`). JSON arrays still parse, for backward compatibility.
    """
    if value is None:
        return []
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.startswith("["):
            return json.loads(stripped)
        # The filter drops empty items, so blank and whitespace-only input yields [].
        return [item.strip() for item in stripped.split(",") if item.strip()]
    return list(value)


# Collection settings that operators may set via env vars. NoDecode disables pydantic-settings'
# JSON parsing and BeforeValidator accepts comma-separated values instead.
CsvList = Annotated[list[str], NoDecode, BeforeValidator(parse_str_collection)]
CsvSet = Annotated[set[str], NoDecode, BeforeValidator(parse_str_collection)]
CsvNetworks = Annotated[list[IPvAnyNetwork], NoDecode, BeforeValidator(parse_str_collection)]

# Railway publishes no ranges for its edge proxy, which reaches the container over the
# project's private network, so trust every private, CGNAT, and loopback range.
DEFAULT_TRUSTED_PROXIES = (
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "100.64.0.0/10",
    "127.0.0.0/8",
    "fc00::/7",
    "::1/128",
)


class Server(BaseModel):
    """Server settings."""

    host: str = Field(default_factory=lambda: "0.0.0.0" if is_docker() else "127.0.0.1")  # noqa: S104
    port: int = Field(default=8000)
    scheme: str = Field(default="https")
    keep_alive: int = Field(default=65)  # 65 seconds > AWS timeout
    reload: bool = Field(default=False)
    reload_dirs: CsvList = Field(default_factory=lambda: [str(MODULE_ROOT_PATH)])
    request_max_body_size: int = Field(default=5_242_880)  # 5MB
    # The one header that carries the real client IP. Trust only a header the edge
    # proxy overwrites, since callers can send any header; empty trusts none.
    client_ip_header: str = Field(default="X-Real-IP")
    # Peers allowed to set client_ip_header. A request from any other peer keeps its
    # socket address; empty trusts no peer.
    trusted_proxies: CsvNetworks = Field(default=DEFAULT_TRUSTED_PROXIES, validate_default=True)

    @computed_field
    @property
    def url(self) -> str:
        """Get the FQDN for the server."""
        port = f":{self.port}" if self.port and self.port not in [80, 443] else ""
        return f"{self.scheme}://{self.host}{port}"


class RedisSettings(BaseModel):
    """Redis settings."""

    url: str = Field(default="redis://localhost:6379/0")
    timeout: int = Field(default=5)
    health_check_interval: int = Field(default=5)
    keepalive: bool = Field(default=True)

    def get_client(self) -> Redis:
        """Create a Redis client with its own connection pool.

        Call once per process; request handlers take the app's shared client through the
        `redis` dependency instead.
        """
        return Redis.from_url(
            url=self.url,
            encoding="utf-8",
            decode_responses=False,
            socket_connect_timeout=self.timeout,
            socket_keepalive=self.keepalive,
            health_check_interval=self.health_check_interval,
        )


class PostgresSettings(BaseModel):
    """PostgreSQL database settings."""

    host: str = Field(default="localhost")
    port: int = Field(default=5432)
    user: str = Field(default="valentina")
    password: str
    database: str = Field(default="valentina-noir")


class StoresSettings(BaseModel):
    """Settings for redis stores."""

    ttl: int = Field(default=60)
    authentication_cache_key: str = Field(default="auth_cache")
    response_cache_key: str = Field(default="response_cache")
    guard_session_key: str = Field(default="guard_session")
    rate_limit_key: str = Field(default="rate_limit")
    user_role_key: str = Field(default="user_role")
    idempotency_key: str = Field(default="idempotency")
    recoup_session_key: str = Field(default="recoup_session")
    jwks_key: str = Field(default="jwks")

    @property
    def generation_ttl(self) -> int:
        """Seconds a cache flush generation is kept.

        A request compares the generation it read before its database lookup with the one
        after it cached the result. The generation must outlive any request, or an expiry
        between the two reads hides a flush.
        """
        return max(2 * self.ttl, 3600)


class RateLimitPolicy(BaseModel):
    """Rate limit policy."""

    name: str
    capacity: int = Field(default=50)
    refill_rate: float
    priority: int = Field(default=0)
    set_headers: bool = Field(default=True)
    set_429_headers: bool = Field(default=True)


class RateLimitSettings(BaseModel):
    """Rate limit settings."""

    encryption_key: str | None = Field(default=None)
    # Keyed by the numbered block in VAPI_RATE_LIMIT__POLICIES__<n>__*. Setting any policy
    # variable replaces these defaults entirely.
    policies: dict[str, RateLimitPolicy] = Field(
        default_factory=lambda: {
            "0": RateLimitPolicy(name="hourly", capacity=1000, refill_rate=0.28),
            "1": RateLimitPolicy(name="burst", capacity=60, refill_rate=1),
        }
    )
    # Honor the X-Testing-Ignore-Rate-Limit header. Any caller can send it, so enable only
    # for tests and local development.
    allow_ignore_header: bool = Field(default=False)


class OAuthSettings(BaseModel):
    """OAuth settings."""

    # Verified identity resolution (identify endpoint). One audience per client app, supplied
    # comma-separated; see parse_str_collection for why JSON arrays are not required.
    apple_audiences: CsvList = Field(default_factory=list)
    google_audiences: CsvList = Field(default_factory=list)
    identity_http_timeout: float = Field(default=10.0)
    jwks_cache_ttl: int = Field(default=21600)  # 6 hours


class CORSSettings(BaseModel):
    """CORS settings."""

    enabled: bool = Field(default=False)
    allowed_origins: CsvList = Field(default_factory=lambda: ["*"])
    allow_origin_regex: str | None = Field(default=None)
    allow_methods: CsvList = Field(
        default_factory=lambda: ["GET", "POST", "PUT", "PATCH", "DELETE"]
    )
    allow_headers: CsvList = Field(
        default_factory=lambda: [
            "Content-Type",
            AUTH_HEADER_KEY,
            ON_BEHALF_OF_HEADER_KEY,
            IDEMPOTENCY_KEY_HEADER,
        ]
    )
    expose_headers: CsvList = Field(
        default_factory=lambda: [
            "Retry-After",
            REQUEST_ID_HEADER,
            "RateLimit",
            "RateLimit-Policy",
        ]
    )
    max_age: int = Field(default=3600)


class AllowedHostsSettings(BaseModel):
    """Allowed hosts settings for host-header validation."""

    enabled: bool = Field(default=False)
    hosts: CsvList = Field(default_factory=lambda: ["*"])


class LoggingSettings(BaseModel):
    """Logging settings."""

    level: LogLevel = Field(default=LogLevel.INFO)
    file_path: Path | None = Field(default=None)

    @field_validator("file_path", mode="before")
    @classmethod
    def empty_string_to_none(cls, v: str | Path | None) -> Path | None:
        """Convert empty strings to None since an empty path is not a valid log file target."""
        if isinstance(v, str) and v.strip() == "":
            return None
        return Path(v) if isinstance(v, str) else v

    json_console: bool = Field(default=False)
    time_in_console: bool = Field(default=True)
    saq_level: LogLevel = Field(default=LogLevel.INFO)
    asgi_server_level: LogLevel = Field(default=LogLevel.INFO)
    root_level: LogLevel = Field(default=LogLevel.INFO)
    log_fields: CsvList = Field(
        default_factory=lambda: [
            "path",
            "method",
            "query",
            "path_params",
            "client",
            "status_code",
            "duration_ms",
            "request_id",
            "developer_id",
            "error_type",
            "error_detail",
            "invalid_parameters",
        ]
    )

    @field_validator("log_fields")
    @classmethod
    def validate_log_fields(cls, v: list[str]) -> list[str]:
        """Reject log field names outside the known catalog so typos fail at startup."""
        unknown = [name for name in v if name not in LOG_FIELDS_CATALOG]
        if unknown:
            msg = (
                f"Unknown log_fields entries: {unknown}. Valid fields: {sorted(LOG_FIELDS_CATALOG)}"
            )
            raise ValueError(msg)
        return v

    obfuscate_headers: CsvSet = Field(
        default_factory=lambda: {"Authorization", AUTH_HEADER_KEY, "X-CSRF-TOKEN"}
    )
    obfuscate_cookies: CsvSet = Field(default_factory=lambda: {"session", "XSRF-TOKEN"})
    log_exceptions: Literal["always", "debug", "never"] = Field(default="always")


class BootstrapAdminSettings(BaseModel):
    """Operator-supplied first global admin, created on a cold start.

    Lets an operator choose the admin's API key as a secret so the API never has to print one.
    Leave every field unset to turn the bootstrap off.
    """

    # Validation errors otherwise echo the raw input, which holds the key.
    model_config = ConfigDict(hide_input_in_errors=True)

    username: str | None = Field(default=None)
    email: str | None = Field(default=None)
    api_key: SecretStr | None = Field(default=None)
    api_key_file: Path | None = Field(default=None)
    _resolved_api_key: str | None = PrivateAttr(default=None)

    @field_validator("username", "email", "api_key", "api_key_file", mode="before")
    @classmethod
    def empty_string_to_none(cls, value: object) -> object:
        """Treat a blank variable as unset, so a placeholder left empty keeps the bootstrap off."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @property
    def is_enabled(self) -> bool:
        """Report whether the operator configured a bootstrap admin."""
        return any(
            value is not None
            for value in (self.username, self.email, self.api_key, self.api_key_file)
        )

    @model_validator(mode="after")
    def validate_bootstrap_admin(self) -> Self:
        """Reject an incomplete or unsafe bootstrap admin so a bad config fails at startup.

        Messages name the environment variable and the rule, never the key value.
        """
        if not self.is_enabled:
            return self

        self._validate_identity()
        key, key_name = self._load_key()
        if len(key) < BOOTSTRAP_ADMIN_API_KEY_MIN_LENGTH:
            msg = f"{key_name} must be at least {BOOTSTRAP_ADMIN_API_KEY_MIN_LENGTH} characters"
            raise ValueError(msg)
        # Printable ASCII without the space: 0x21 through 0x7E
        if not (key.isascii() and key.isprintable() and " " not in key):
            msg = f"{key_name} must be printable ASCII with no whitespace"
            raise ValueError(msg)
        # Kept private so the fields stay as supplied and the model re-validates cleanly
        self._resolved_api_key = key
        return self

    def _validate_identity(self) -> None:
        """Require a username and a well-formed email that fit the Developer columns.

        The username is checked in its stored form, which the Developer model applies on save.
        """
        username_var = f"{ENVAR_PREFIX}BOOTSTRAP_ADMIN__USERNAME"
        email_var = f"{ENVAR_PREFIX}BOOTSTRAP_ADMIN__EMAIL"
        username = self.username or ""
        email = self.email or ""

        normalized_username = normalize_username(username)
        if not normalized_username:
            msg = f"{username_var} is required and must contain at least one letter or digit"
            raise ValueError(msg)
        if len(normalized_username) > USERNAME_MAX_LENGTH:
            msg = f"{username_var} must be at most {USERNAME_MAX_LENGTH} characters"
            raise ValueError(msg)
        if len(email) > EMAIL_MAX_LENGTH:
            msg = f"{email_var} must be at most {EMAIL_MAX_LENGTH} characters"
            raise ValueError(msg)
        if not is_email_format(email):
            msg = f"{email_var} is required and must be a valid email address"
            raise ValueError(msg)

    def _load_key(self) -> tuple[str, str]:
        """Return the key and the variable it came from, reading the file at most once."""
        key_var = f"{ENVAR_PREFIX}BOOTSTRAP_ADMIN__API_KEY"
        key_file_var = f"{key_var}_FILE"

        if self.api_key is not None:
            if self.api_key_file is not None:
                msg = f"Set exactly one of {key_var} or {key_file_var}, not both"
                raise ValueError(msg)
            return self.api_key.get_secret_value(), key_var

        if self.api_key_file is None:
            msg = f"One of {key_var} or {key_file_var} is required when the bootstrap admin is set"
            raise ValueError(msg)
        try:
            file_api_key = self.api_key_file.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError) as exc:
            msg = f"{key_file_var} must name a readable UTF-8 file, got {str(self.api_key_file)!r}"
            raise ValueError(msg) from exc
        return file_api_key, key_file_var

    def resolved_api_key(self) -> str:
        """Return the bootstrap admin's API key so the caller can hash and store it.

        Raises:
            ValueError: If the bootstrap admin is not configured.
        """
        if self._resolved_api_key is not None:
            return self._resolved_api_key
        msg = "The bootstrap admin is not configured, so it has no API key"
        raise ValueError(msg)


class Settings(BaseSettings):
    """API application settings."""

    # Nested validation errors echo the raw input, which holds the bootstrap admin key.
    model_config = SettingsConfigDict(
        hide_input_in_errors=True,
        env_prefix=ENVAR_PREFIX,
        extra="ignore",
        case_sensitive=False,
        env_nested_delimiter="__",
    )

    name: str
    debug: bool = Field(default=False)

    authentication_encryption_key: str

    docker_migrate: bool = Field(default=False)
    docker_seed: bool = Field(default=False)

    log: LoggingSettings = LoggingSettings()
    cors: CORSSettings = CORSSettings()
    allowed_hosts: AllowedHostsSettings = AllowedHostsSettings()
    postgres: PostgresSettings
    oauth: OAuthSettings = OAuthSettings()
    rate_limit: RateLimitSettings = RateLimitSettings()
    redis: RedisSettings = RedisSettings()
    server: Server = Server()
    stores: StoresSettings = StoresSettings()
    aws: AWSSettings = AWSSettings()
    saq: SAQSettings = SAQSettings()
    backup: BackupSettings = BackupSettings()
    retention: RetentionSettings = RetentionSettings()
    bootstrap_admin: BootstrapAdminSettings = BootstrapAdminSettings()

    @computed_field
    @property
    def slug(self) -> str:
        """Get the slug for the application."""
        return slugify(self.name)


settings = Settings()
