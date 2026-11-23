"""String utilities."""

from __future__ import annotations

import random
import re
import string
import unicodedata

__all__ = (
    "EMAIL_PATTERN",
    "EMAIL_PATTERN_UNANCHORED",
    "convert_int_to_emoji",
    "is_email_format",
    "normalize_username",
    "random_string",
    "slugify",
)

# One @ with non-empty local and domain parts, and at least one dot in the domain
# Unanchored so callers can embed it in a larger pattern
EMAIL_PATTERN_UNANCHORED: str = r"[^@\s]+@[^@\s]+\.[^@\s]+"
EMAIL_PATTERN: str = rf"^{EMAIL_PATTERN_UNANCHORED}$"
_EMAIL_RE = re.compile(EMAIL_PATTERN)

_EMOJI_MAP: tuple[tuple[str, str], ...] = (
    (":zero:", "0️⃣"),
    (":one:", "1️⃣"),
    (":two:", "2️⃣"),
    (":three:", "3️⃣"),
    (":four:", "4️⃣"),
    (":five:", "5️⃣"),
    (":six:", "6️⃣"),
    (":seven:", "7️⃣"),
    (":eight:", "8️⃣"),
    (":nine:", "9️⃣"),
    (":keycap_ten:", "🔟"),
)


def slugify(value: str, *, separator: str | None = None, allow_unicode: bool = False) -> str:
    """Generate an ASCII (or Unicode) slug from the given string.

    Args:
        value (str): The input string to slugify.
        separator (str, optional): The separator to use in place of spaces and hyphens.
            If `None`, hyphens are used (the default is None).
        allow_unicode (bool, optional): Whether to allow Unicode characters in the output.
            If False, non-ASCII characters are removed (the default is False).

    Returns:
        str: A slugified version of the input string.
    """
    if allow_unicode:
        value = unicodedata.normalize("NFKC", value)
    else:
        value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^\w\s-]", "", value.lower())
    if separator is not None:
        return re.sub(r"[-\s]+", "-", value).strip("-_").replace("-", separator)
    return re.sub(r"[-\s]+", "-", value).strip("-_")


def normalize_username(value: str) -> str:
    """Return the form a developer username is stored in.

    Use before matching a supplied username against stored rows, so lookups and collision
    checks compare the same value the database holds. Lives here rather than on the model so
    settings can validate a username without loading the database models.

    Args:
        value: The username as supplied.

    Returns:
        str: The stored form of the username. Empty when the input has no letters or digits.
    """
    return slugify(value)


def is_email_format(value: str) -> bool:
    """Report whether a string looks like an email address.

    Use wherever an email is accepted, so models, request types, and settings share one rule.

    Args:
        value: The string to check.

    Returns:
        bool: True when the value matches `EMAIL_PATTERN`.
    """
    return _EMAIL_RE.match(value) is not None


def convert_int_to_emoji(*, num: int, as_shortcode: bool = False) -> str:
    """Convert an integer to a unicode emoji or a string.

    This method converts an integer to its corresponding emoji representation if it is between 0 and 10. For integers outside this range, it returns the number as a string. Optionally, it can wrap numbers larger than emojis within in markdown <pre> markers.

    Args:
        num (int): The integer to convert.
        as_shortcode (bool, optional): Whether to return a shortcode instead of a unicode emoji. Defaults to False.

    Returns:
        str: The emoji corresponding to the integer, or the integer as a string.

    """
    if not (0 <= num <= 10):  # noqa: PLR2004
        return f"`{num}`" if as_shortcode else str(num)

    shortcode, unicode_emoji = _EMOJI_MAP[num]
    return shortcode if as_shortcode else unicode_emoji


def random_string(length: int) -> str:
    """Generate a random string of ASCII letters with the specified length.

    Create a string by randomly selecting characters from ASCII letters (a-z, A-Z). Useful for generating random identifiers, test data, or temporary names.

    Args:
        length (int): The desired length of the generated string

    Returns:
        str: A string of random ASCII letters with the specified length

    Example:
        >>> assert len(random_string(10)) == 10
    """
    return "".join(random.choice(string.ascii_letters) for _ in range(length))
