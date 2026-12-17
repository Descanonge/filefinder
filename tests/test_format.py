"""Test regex generation from format string.

All possible formats are tested using hypothesis (for fill character, width and
precision).

For each generated format object, and any number (using hypothesis):
* check that the generated regex match the formatted number
* check that we can parse the number back
"""

import re
from dataclasses import dataclass
from typing import Any

import pytest
from hypothesis import given
from lib.format_generation import FormatSpecs, StFormat

from filefinder.format import (
    DangerousFormatError,
    Format,
    FormatAbstract,
    FormatError,
    FormatFloat,
    FormatInteger,
    FormatString,
    InvalidFormatTypeError,
)


@dataclass
class FormatExample:
    fmt: str
    rgx: str
    type: type[FormatAbstract]


examples = [
    FormatExample(fmt="d", rgx=r"-?\d+", type=FormatInteger),
    FormatExample(fmt="+05d", rgx=r"[+-]0*\d+", type=FormatInteger),
    FormatExample(fmt="_<5d", rgx=r"-?\d+_*", type=FormatInteger),  # left align
    FormatExample(
        fmt="_<d", rgx=r"-?\d+", type=FormatInteger
    ),  # no align if width is not present
    FormatExample(fmt=".1f", rgx=r"-?\d+\.\d{1}", type=FormatFloat),
    FormatExample(fmt=".2E", rgx=r"-?\d\.\d{2}E[+-]\d{2,3}", type=FormatFloat),
    FormatExample(fmt="+.1E", rgx=r"[+-]\d\.\d{1}E[+-]\d{2,3}", type=FormatFloat),
    FormatExample(fmt="s", rgx=r".*?\ *", type=FormatString),
    FormatExample(fmt="_^s", rgx=r"_*.*?_*", type=FormatString),
]


@pytest.mark.parametrize("ref", examples)
def test_manual(ref: FormatExample) -> None:
    """Some hand-crafted examples."""
    fmt_obj = Format(ref.fmt)
    assert isinstance(fmt_obj, ref.type)
    assert fmt_obj.get_regex() == ref.rgx


@given(*StFormat.format_and_value())
def test_regex_match(specs: FormatSpecs, value: Any) -> None:
    """The regex matches a formatted number."""
    fmt = Format(specs.format_string)

    string = fmt.format(value)
    pattern = fmt.get_regex()
    m = re.fullmatch(pattern, string)
    assert m is not None, f"Could not parse '{string}' with regex '{pattern}'"


@given(*StFormat.format_and_value())
def test_parse_back(specs: FormatSpecs, value: Any) -> None:
    """Round trip: value -> formatted -> parsed."""
    fmt = Format(specs.format_string)

    string = fmt.format(value)
    parsed = fmt.parse(string)
    assert value == parsed


@pytest.mark.parametrize(
    "ref", [ref for ref in examples if not issubclass(ref.type, FormatString)]
)
def test_bad_match(ref: FormatExample) -> None:
    fmt = Format(ref.fmt)
    rgx = fmt.get_regex()
    assert re.fullmatch(rgx, "wrong") is None


@pytest.mark.parametrize(
    "ref", [ref for ref in examples if not issubclass(ref.type, FormatString)]
)
def test_bad_parse(ref: FormatExample) -> None:
    fmt = Format(ref.fmt)
    with pytest.raises(ValueError):
        fmt.parse("unparsable")


@pytest.mark.parametrize("fmt", [">05g", "4>5b"])
def test_unsupported_format_type(fmt: str) -> None:
    """Test ambiguous formats."""
    with pytest.raises(InvalidFormatTypeError):
        Format(fmt)


@pytest.mark.parametrize(
    "fmt",
    [">05d", "4>5d", "4<5f", "2^3d", "-^6f"],
)
def test_dangerous_formats(fmt: str) -> None:
    """Test ambiguous formats."""
    with pytest.raises(DangerousFormatError):
        Format(fmt)


@pytest.mark.parametrize(
    "fmt",
    ["#s", "^#5s", "+s", "-s", "5,s"],
)
def test_bad_s_formats(fmt: str) -> None:
    """Test ambiguous formats."""
    with pytest.raises(FormatError):
        Format(fmt)


@pytest.mark.parametrize(
    "fmt,expected",
    [
        ("05s", "FormatString[05s]"),
        ("04d", "FormatInteger[04d]"),
        ("-.2f", "FormatFloat[-.2f]"),
        ("+.1E", "FormatFloat[+.1E]"),
    ],
)
def test_repr(fmt: str, expected: str) -> None:
    assert str(Format(fmt)) == expected
