"""General utilities for testing."""

import datetime as dt
import re
from collections.abc import Iterable
from typing import Any, Protocol, TypeVar

import hypothesis.strategies as st
from _pytest.logging import LogCaptureFixture

from filefinder.group import Group

MAX_CODEPOINT = 1024
MAX_TEXT_SIZE = 32

T = TypeVar("T")


class Drawer(Protocol):
    def __call__(self, strat: st.SearchStrategy[T], /) -> T: ...


# Example datetime used to test all date elements, and the expected value and
# formatted string of each element for that datetime.
EXAMPLE_DATE = dt.datetime(
    2026,
    10,
    22,
    18,
    20,
    43,
    214733,
    tzinfo=dt.timezone(dt.timedelta(hours=1, minutes=21)),
)
EXAMPLE_DATE_VALUES: dict[str, tuple[Any, str]] = {
    "a": ("Thu", "Thu"),
    "A": ("Thursday", "Thursday"),
    "b": ("Oct", "Oct"),
    "B": ("October", "October"),
    "d": (22, "22"),
    "f": (214733, "214733"),
    "F": ("2026-10-22", "2026-10-22"),
    "H": (18, "18"),
    "I": (6, "06"),
    "j": (295, "295"),
    "m": (10, "10"),
    "M": (20, "20"),
    "p": ("PM", "PM"),
    "P": ("pm", "pm"),
    "s": (1792688383.214733, "1792688383.214733"),
    "S": (43, "43"),
    "T": ("182043", "182043"),
    "u": (4, "4"),
    "U": (42, "42"),
    "w": (4, "4"),
    "W": (42, "42"),
    "x": ("20261022", "20261022"),
    "Y": (2026, "2026"),
    "z": ("+0121", "+0121"),
}


def text(
    exclude_characters: Iterable[str] | None = None,
    exclude_categories: Iterable[str] = ("Cc",),
    min_size: int = 0,
    max_size: int = MAX_TEXT_SIZE,
) -> st.SearchStrategy[str]:
    if exclude_characters is None:
        exclude_characters = []

    alphabet = st.characters(
        exclude_characters=list(exclude_characters),
        exclude_categories=list(exclude_categories),  # pyrefly: ignore[bad-argument-type]
        max_codepoint=MAX_CODEPOINT,
    )
    return st.text(alphabet=alphabet, min_size=min_size, max_size=max_size)


def assert_fixed(
    group: Group, expected_value: Any, expected_kind: str | None = None
) -> None:
    assert group._fix is not None
    kind, value = group._fix
    assert value == expected_value
    if expected_kind is not None:
        assert kind == expected_kind


def assert_unfixed(group: Group) -> None:
    assert group._fix is None


def assert_log_record(caplog: LogCaptureFixture, pattern: str, level: str) -> None:
    for record in caplog.records:
        if record.levelname == level and re.match(pattern, record.message) is not None:
            return
    raise AssertionError(f"No log found with pattern '{pattern}' and level '{level}'")


def form(fmt: str, value: Any) -> str:
    """Format a value from a format string.

    The format does not include the starting ':'.
    """
    return f"{{:{fmt}}}".format(value)
