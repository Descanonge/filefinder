"""General utilities for testing."""

from collections.abc import Iterable
from typing import Any, Protocol, TypeVar

import hypothesis.strategies as st

from filefinder.group import Group

MAX_CODEPOINT = 1024
MAX_TEXT_SIZE = 32

T = TypeVar("T")


class Drawer(Protocol):
    def __call__(self, strat: st.SearchStrategy[T], /) -> T: ...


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


def form(fmt: str, value: Any) -> str:
    """Format a value from a format string.

    The format does not include the starting ':'.
    """
    return f"{{:{fmt}}}".format(value)
