"""Tests for shared config parsing in base settings."""

from pathlib import Path

import pytest
from pydantic import BaseModel, ValidationError

from vapi.config.base import (
    AllowedHostsSettings,
    BootstrapAdminSettings,
    CORSSettings,
    LoggingSettings,
    OAuthSettings,
    PostgresSettings,
    RateLimitSettings,
    Server,
    Settings,
    parse_str_collection,
)


def test_settings_ignore_env_secret_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify settings come only from the environment, never from a `.env.secret` file."""
    # Given a `.env.secret` in the working directory that sets a variable the environment does not
    (tmp_path / ".env.secret").write_text("VAPI_DOCKER_MIGRATE=true\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("VAPI_DOCKER_MIGRATE", raising=False)

    # When the settings are built
    loaded = Settings()

    # Then the file's value is not applied
    assert loaded.docker_migrate is False


def test_settings_require_postgres_password(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify settings fail to load when the database password is not set."""
    # Given an environment with no database password
    monkeypatch.delenv("VAPI_POSTGRES__PASSWORD", raising=False)

    # When the settings are built
    with pytest.raises(ValidationError) as exc_info:
        Settings()

    # Then validation names the missing password
    assert ("postgres", "password") in [error["loc"] for error in exc_info.value.errors()]


def test_postgres_settings_have_no_default_password() -> None:
    """Verify the database settings never fall back to a built-in password."""
    # Given no password argument

    # When the database settings are built
    with pytest.raises(ValidationError) as exc_info:
        PostgresSettings()

    # Then validation reports the password as required
    assert [error["loc"] for error in exc_info.value.errors()] == [("password",)]


def test_rate_limit_policies_default_to_hourly_and_burst() -> None:
    """Verify the global rate limits are enforced when no policy is configured."""
    # Given no configured rate limit policies

    # When the rate limit settings are built
    loaded = RateLimitSettings()

    # Then the hourly and burst policies apply
    assert {
        policy.name: (policy.capacity, policy.refill_rate) for policy in loaded.policies.values()
    } == {"hourly": (1000, 0.28), "burst": (60, 1.0)}


def test_rate_limit_policies_from_env_replace_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify configured policies replace the defaults instead of merging with them."""
    # Given one policy configured in the environment
    monkeypatch.setenv("VAPI_RATE_LIMIT__POLICIES__0__NAME", "custom")
    monkeypatch.setenv("VAPI_RATE_LIMIT__POLICIES__0__CAPACITY", "5")
    monkeypatch.setenv("VAPI_RATE_LIMIT__POLICIES__0__REFILL_RATE", "0.1")

    # When the settings are built
    loaded = Settings()

    # Then only the configured policy applies
    assert [policy.name for policy in loaded.rate_limit.policies.values()] == ["custom"]


def test_trusted_proxies_parse_csv_networks() -> None:
    """Verify trusted proxies accept comma-separated CIDRs and bare addresses."""
    # Given trusted proxies as a comma-separated string
    # When the server settings are built
    server = Server(trusted_proxies="10.0.0.0/8, fd12::/16,203.0.113.9")

    # Then each entry becomes a network, with a bare address as a single-host network
    assert [str(network) for network in server.trusted_proxies] == [
        "10.0.0.0/8",
        "fd12::/16",
        "203.0.113.9/32",
    ]


def test_trusted_proxies_reject_invalid_network() -> None:
    """Verify a malformed trusted proxy entry fails at startup instead of trusting nothing."""
    # Given a trusted proxy entry that is not a network
    # When the server settings are built
    # Then validation fails
    with pytest.raises(ValidationError):
        Server(trusted_proxies="10.0.0.0/8,not-a-network")


class TestParseStrCollection:
    """Test the comma-separated collection parser."""

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("com.example.app", ["com.example.app"]),
            ("a.com, b.com ,c.com", ["a.com", "b.com", "c.com"]),
            ("", []),
            ("   ", []),
            ('["a.com", "b.com"]', ["a.com", "b.com"]),  # legacy JSON-array form
            (None, []),
            (["a.com"], ["a.com"]),
            ({"a.com"}, ["a.com"]),
        ],
    )
    def test_parse_str_collection_formats(
        self, raw: str | list[str] | set[str] | None, expected: list[str]
    ) -> None:
        """Verify values parse from comma-separated, JSON-array, sequence, and empty inputs."""
        # Given a raw collection value in one of the supported formats

        # When the parser normalizes it
        result = parse_str_collection(raw)

        # Then the result is a list of strings
        assert result == expected


class TestCsvFieldWiring:
    """Test that NoDecode + BeforeValidator are wired onto the collection settings fields."""

    @pytest.mark.parametrize(
        ("model", "field", "raw", "expected"),
        [
            (OAuthSettings, "apple_audiences", "com.a.app, com.b.app", ["com.a.app", "com.b.app"]),
            (
                CORSSettings,
                "allowed_origins",
                "https://a.com,https://b.com",
                ["https://a.com", "https://b.com"],
            ),
            (
                AllowedHostsSettings,
                "hosts",
                "a.example.com,b.example.com",
                ["a.example.com", "b.example.com"],
            ),
            (LoggingSettings, "obfuscate_headers", "X-Foo,X-Bar", {"X-Foo", "X-Bar"}),
        ],
    )
    def test_collection_field_accepts_csv(
        self,
        model: type[BaseModel],
        field: str,
        raw: str,
        expected: list[str] | set[str],
    ) -> None:
        """Verify NoDecode collection fields parse a comma-separated string into a collection."""
        # Given a collection field supplied as a comma-separated string
        # When the settings model is built
        settings = model(**{field: raw})

        # Then the value is parsed into the expected list or set
        assert getattr(settings, field) == expected

    def test_log_fields_csv_still_validated_against_catalog(self) -> None:
        """Verify the catalog validator still runs after comma-separated parsing."""
        # Given a comma-separated log_fields value containing an unknown field
        # When the logging settings are built
        # Then the catalog after-validator rejects the unknown entry
        with pytest.raises(ValueError, match="Unknown log_fields entries"):
            LoggingSettings(log_fields="path,not_a_real_field")


_BOOTSTRAP_KEY = "a" * 32
_BOOTSTRAP_BASE = {"username": "admin", "email": "admin@example.com"}


def _resolve_bootstrap_kwargs(kwargs: dict[str, str], tmp_path: Path) -> dict[str, str | Path]:
    """Replace file placeholders in bootstrap kwargs with real paths under tmp_path."""
    key_file = tmp_path / "key"
    key_file.write_text(_BOOTSTRAP_KEY + "\n", encoding="utf-8")
    binary_file = tmp_path / "binary"
    binary_file.write_bytes(b"\xff\xfe" * 20)
    paths = {
        "KEY_FILE": key_file,
        "ABSENT_FILE": tmp_path / "absent",
        "BINARY_FILE": binary_file,
    }
    return {name: paths.get(value, value) for name, value in kwargs.items()}


@pytest.mark.parametrize(
    "kwargs",
    [
        pytest.param({}, id="unset"),
        pytest.param({"username": "", "email": " ", "api_key": "", "api_key_file": ""}, id="blank"),
    ],
)
def test_bootstrap_admin_settings_disabled_when_unset(kwargs: dict[str, str]) -> None:
    """Verify an unset or blank bootstrap group turns the bootstrap off."""
    # Given no bootstrap admin values, or blank placeholders

    # When the settings are built
    loaded = BootstrapAdminSettings(**kwargs)

    # Then the bootstrap is disabled
    assert loaded.is_enabled is False


@pytest.mark.parametrize(
    ("kwargs", "expected_username"),
    [
        pytest.param({**_BOOTSTRAP_BASE, "api_key": _BOOTSTRAP_KEY}, "admin", id="by-value"),
        pytest.param({**_BOOTSTRAP_BASE, "api_key_file": "KEY_FILE"}, "admin", id="by-file"),
        pytest.param(
            {"username": "First Admin", "email": "admin@example.com", "api_key": _BOOTSTRAP_KEY},
            "First Admin",
            id="mixed-case-username-kept-as-supplied",
        ),
    ],
)
def test_bootstrap_admin_settings_accept_valid_input(
    tmp_path: Path, kwargs: dict[str, str], expected_username: str
) -> None:
    """Verify valid input loads with the username as supplied and the supplied key."""
    # Given valid bootstrap admin values, with file placeholders resolved to paths
    resolved = _resolve_bootstrap_kwargs(kwargs, tmp_path)

    # When the settings are built
    loaded = BootstrapAdminSettings(**resolved)

    # Then the bootstrap is on with the supplied username and key
    assert loaded.is_enabled is True
    assert loaded.username == expected_username
    assert loaded.resolved_api_key() == _BOOTSTRAP_KEY


@pytest.mark.parametrize(
    ("kwargs", "expected_error"),
    [
        pytest.param(
            {"email": "admin@example.com", "api_key": _BOOTSTRAP_KEY},
            "VAPI_BOOTSTRAP_ADMIN__USERNAME",
            id="missing-username",
        ),
        pytest.param(
            {"username": "admin", "api_key": _BOOTSTRAP_KEY},
            "VAPI_BOOTSTRAP_ADMIN__EMAIL",
            id="missing-email",
        ),
        pytest.param(_BOOTSTRAP_BASE, "VAPI_BOOTSTRAP_ADMIN__API_KEY", id="no-key"),
        pytest.param(
            {**_BOOTSTRAP_BASE, "api_key": _BOOTSTRAP_KEY, "api_key_file": "KEY_FILE"},
            "exactly one",
            id="both-keys",
        ),
        pytest.param(
            {**_BOOTSTRAP_BASE, "api_key_file": "ABSENT_FILE"},
            "VAPI_BOOTSTRAP_ADMIN__API_KEY_FILE",
            id="missing-file",
        ),
        pytest.param({**_BOOTSTRAP_BASE, "api_key": "a" * 31}, "32", id="short-key"),
        pytest.param(
            {**_BOOTSTRAP_BASE, "api_key": "a" * 16 + " " + "a" * 16},
            "whitespace",
            id="whitespace-key",
        ),
        pytest.param(
            {**_BOOTSTRAP_BASE, "api_key": "a" * 31 + "\u00e9"},
            "printable ASCII",
            id="non-ascii-key",
        ),
        pytest.param(
            {**_BOOTSTRAP_BASE, "api_key": "a" * 31 + "\x07"},
            "printable ASCII",
            id="control-char-key",
        ),
        pytest.param(
            {**_BOOTSTRAP_BASE, "api_key_file": "BINARY_FILE"},
            "VAPI_BOOTSTRAP_ADMIN__API_KEY_FILE",
            id="non-utf8-file",
        ),
        pytest.param(
            {"username": "admin", "email": "not-an-email", "api_key": _BOOTSTRAP_KEY},
            "VAPI_BOOTSTRAP_ADMIN__EMAIL",
            id="bad-email",
        ),
        pytest.param(
            {"username": "u" * 51, "email": "admin@example.com", "api_key": _BOOTSTRAP_KEY},
            "VAPI_BOOTSTRAP_ADMIN__USERNAME",
            id="long-username",
        ),
        pytest.param(
            {"username": "!!!", "email": "admin@example.com", "api_key": _BOOTSTRAP_KEY},
            "VAPI_BOOTSTRAP_ADMIN__USERNAME",
            id="unslugifiable-username",
        ),
    ],
)
def test_bootstrap_admin_settings_reject_invalid_input(
    tmp_path: Path, kwargs: dict[str, str], expected_error: str
) -> None:
    """Verify each bootstrap admin rule rejects bad input with a message naming the variable."""
    # Given invalid bootstrap admin values, with file placeholders resolved to paths
    resolved = _resolve_bootstrap_kwargs(kwargs, tmp_path)

    # When the settings are built
    with pytest.raises(ValidationError) as exc_info:
        BootstrapAdminSettings(**resolved)

    # Then the error names the rule and never leaks the key
    assert expected_error in str(exc_info.value)
    assert "a" * 16 not in str(exc_info.value)


def test_settings_load_bootstrap_admin_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify the bootstrap admin loads from VAPI_BOOTSTRAP_ADMIN__ variables."""
    # Given bootstrap variables in the environment
    monkeypatch.setenv("VAPI_BOOTSTRAP_ADMIN__USERNAME", "admin")
    monkeypatch.setenv("VAPI_BOOTSTRAP_ADMIN__EMAIL", "admin@example.com")
    monkeypatch.setenv("VAPI_BOOTSTRAP_ADMIN__API_KEY", _BOOTSTRAP_KEY)

    # When the settings are built
    loaded = Settings()

    # Then the group carries the values
    assert loaded.bootstrap_admin.username == "admin"
    assert loaded.bootstrap_admin.resolved_api_key() == _BOOTSTRAP_KEY


def test_settings_error_from_env_never_includes_bootstrap_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify a failing startup load does not print the bootstrap key."""
    # Given a bootstrap config with a bad email in the environment
    marker_key = "marker-" + "k" * 32
    monkeypatch.setenv("VAPI_BOOTSTRAP_ADMIN__USERNAME", "admin")
    monkeypatch.setenv("VAPI_BOOTSTRAP_ADMIN__EMAIL", "not-an-email")
    monkeypatch.setenv("VAPI_BOOTSTRAP_ADMIN__API_KEY", marker_key)

    # When the settings are built
    with pytest.raises(ValidationError) as exc_info:
        Settings()

    # Then the error names the variable and omits the key
    assert "VAPI_BOOTSTRAP_ADMIN__EMAIL" in str(exc_info.value)
    assert marker_key not in str(exc_info.value)
