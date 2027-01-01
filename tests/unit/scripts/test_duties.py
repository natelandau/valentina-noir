"""Unit tests for the helpers in duties.py."""

from pathlib import Path

import duties
import pytest


@pytest.mark.parametrize(
    ("paths", "junit", "expected"),
    [
        ((), None, ["gate-cache", "--name", "t", "--", "pytest"]),
        (
            ("src/", "uv.lock"),
            None,
            ["gate-cache", "--name", "t", "--path", "src/", "--path", "uv.lock", "--", "pytest"],
        ),
        ((), Path("r.xml"), ["gate-cache", "--name", "t", "--junit", "r.xml", "--", "pytest"]),
    ],
)
def test_gated(paths: tuple[str, ...], junit: Path | None, expected: list[str]) -> None:
    """Verify each path and the JUnit report become gate-cache options before the command."""
    # Then
    assert duties.gated("t", ["pytest"], paths, junit=junit) == expected


def test_test_gate_paths_exist() -> None:
    """Verify every watched path exists, since gate-cache runs uncached on a path that matches nothing."""
    # Then
    for path in duties.TEST_GATE_PATHS:
        assert (duties.PROJECT_ROOT / path).exists(), path


def test_test_gate_paths_include_suite_inputs() -> None:
    """Verify the gate watches the task file and interpreter pin, which the suite also depends on."""
    # Then
    assert {"duties.py", ".python-version", "compose.yml"} <= set(duties.TEST_GATE_PATHS)


def test_pin_uv_image_moves_tag_and_digest_together() -> None:
    """Verify the digest follows the tag, and other pinned images stay as they are."""
    # Given
    python_image = f"FROM python:3.13-slim-trixie@sha256:{'c' * 64} AS base\n"
    uv_image = "FROM ghcr.io/astral-sh/uv:{}-python3.13-trixie-slim@sha256:{} AS builder\n"
    dockerfile_content = uv_image.format("0.13.11", "a" * 64) + python_image

    # When
    pinned_content = duties.pin_uv_image(dockerfile_content, "0.14.0", f"sha256:{'b' * 64}")

    # Then
    assert pinned_content == uv_image.format("0.14.0", "b" * 64) + python_image
