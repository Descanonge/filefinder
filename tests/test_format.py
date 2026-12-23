"""Test regex generation from format string.

All possible formats are tested using hypothesis (for fill character, width and
precision).

For each generated format object, and any number (using hypothesis):
* check that the generated regex match the formatted number
* check that we can parse the number back
"""

import re
import sys
from typing import Any

import pytest
from hypothesis import given
from lib.format_generation import FormatSpecsDrawn, StFormat

from filefinder.format import (
    DangerousFormatError,
    Format,
    FormatError,
    FormatFloat,
    FormatInteger,
    FormatNumberAbstract,
    FormatSpecs,
    FormatString,
)


class TestSpecsParsing:
    @pytest.mark.parametrize(
        "fmt,ref",
        [
            ("s", {}),
            ("_^5s", {"fill": "_", "align": "^", "width": 5}),
            ("+05d", {"sign": "+", "width": 5, "fill": "0", "align": "="}),
            (".1f", {"precision": 1}),
            ("+.4,f", {"sign": "+", "precision": 4, "precision_grouping": ","}),
        ],
    )
    def test_manual(self, fmt: str, ref: dict[str, Any]) -> None:
        specs = FormatSpecs.from_string(fmt)
        for opt in specs.OPTIONS:
            if opt in ref:
                assert getattr(specs, opt) == ref[opt]
            else:
                assert opt not in specs

    @given(ref=StFormat.format())
    def test_hp(self, ref: FormatSpecsDrawn) -> None:
        specs = FormatSpecs.from_string(ref.format_string)

        expected = {}
        for opt in specs.OPTIONS:
            value = getattr(ref, opt)
            if value is not None:
                expected[opt] = value

        if ref.zero:
            expected.setdefault("fill", "0")
            if ref.type != "s":
                expected.setdefault("align", "=")

        for opt, value in expected.items():
            assert getattr(specs, opt) == value


class TestFormatParsing:
    @pytest.mark.parametrize(
        "fmt,ref",
        [
            ("_^5s", {"fill": "_", "align": "^", "width": 5}),
            ("+05d", {"sign": "+", "width": 5, "fill": "0", "align": "="}),
            (".1f", {"precision": 1}),
            ("+.4,f", {"sign": "+", "precision": 4, "precision_grouping": ","}),
        ],
    )
    def test_manual(self, fmt: str, ref: dict[str, Any]) -> None:
        fmt_obj = FormatSpecs.from_string(fmt)
        for k, v in ref.items():
            assert getattr(fmt_obj, k) == v

    @pytest.mark.parametrize(
        "fmt,ref",
        [
            ("s", {"fill": " ", "align": "<"}),
            ("d", {"fill": " ", "align": ">"}),
            ("0d", {"fill": "0", "align": "="}),
            ("f", {"fill": " ", "align": ">", "precision": 6}),
            ("0f", {"fill": "0", "align": "=", "precision": 6}),
            ("0e", {"fill": "0", "align": "=", "precision": 6}),
        ],
    )
    def test_defaults(self, fmt: str, ref: dict[str, Any]) -> None:
        specs = Format.from_string(fmt)
        for k, v in ref.items():
            assert getattr(specs, k) == v

    @pytest.mark.parametrize("fmt", [">05g", "4>5b"])
    def test_unsupported_format_type(self, fmt: str) -> None:
        """Test ambiguous formats."""
        with pytest.raises(FormatError):
            Format.from_string(fmt)

    @pytest.mark.parametrize(
        "fmt",
        [">05d", "4>5d", "4<5f", "2^3d", "-^6f"],
    )
    def test_dangerous_formats(self, fmt: str) -> None:
        """Test ambiguous formats."""
        with pytest.raises(DangerousFormatError):
            Format.from_string(fmt)

    @pytest.mark.parametrize(
        "fmt",
        ["#s", "^#5s", "+s", "-s", "5,s"],
    )
    def test_bad_s_formats(self, fmt: str) -> None:
        """Test ambiguous formats."""
        with pytest.raises(FormatError):
            Format.from_string(fmt)

    @pytest.mark.parametrize(
        "fmt,expected",
        [
            ("05s", "FormatString[05s]"),
            ("04d", "FormatInteger[04d]"),
            ("-.2f", "FormatFloat[-.2f]"),
            ("+.1E", "FormatFloat[+.1E]"),
        ],
    )
    def test_repr(self, fmt: str, expected: str) -> None:
        assert str(Format.from_string(fmt)) == expected

    @pytest.mark.parametrize("cls", [Format, FormatNumberAbstract])
    def test_abstract_types(self, cls: type[Format]) -> None:
        with pytest.raises(NotImplementedError):
            cls("", "")

    @given(ref=StFormat.format(typ="s"))
    def test_string_hp(self, ref: FormatSpecsDrawn) -> None:
        fmt_obj = Format.from_string(ref.format_string)
        assert fmt_obj.type == ref.type
        assert isinstance(fmt_obj, FormatString)

        for opt in ["fill", "align", "width"]:
            ref_value = getattr(ref, opt)
            if ref_value is not None:
                assert getattr(fmt_obj, opt) == ref_value

    @given(ref=StFormat.format(typ="d"))
    def test_int_hp(self, ref: FormatSpecsDrawn) -> None:
        fmt_obj = Format.from_string(ref.format_string)
        assert fmt_obj.type == ref.type
        assert isinstance(fmt_obj, FormatInteger)

        for opt in ["fill", "align", "sign", "grouping", "width"]:
            ref_value = getattr(ref, opt)
            if ref_value is not None:
                assert getattr(fmt_obj, opt) == ref_value

    @given(ref=StFormat.format(typ="feE"))
    def test_float_hp(self, ref: FormatSpecsDrawn) -> None:
        fmt_obj = Format.from_string(ref.format_string)
        assert fmt_obj.type == ref.type
        assert isinstance(fmt_obj, FormatFloat)

        for opt in [
            "fill",
            "align",
            "sign",
            "grouping",
            "width",
            "precision",
            "precision_grouping",
        ]:
            ref_value = getattr(ref, opt)
            if ref_value is not None:
                assert getattr(fmt_obj, opt) == ref_value

        assert ref.alternate == fmt_obj.alternate


class TestRegex:
    @pytest.mark.parametrize(
        "fmt,expected_rgx",
        [
            ("d", r"-?\d+"),
            ("+05d", r"[+-]0*\d+"),
            ("_<5d", r"-?\d+_*"),
            ("_<d", r"-?\d+"),
            (".1f", r"-?\d+\.\d+"),
            (".4_f", r"-?\d+\.(?:\d{3}_)*\d\d?\d?"),
            (".2E", r"-?\d\.\d+E[+-]\d{2,3}"),
            ("+.1E", r"[+-]\d\.\d+E[+-]\d{2,3}"),
            ("s", r".*?"),
            ("_^5s", r"_*.*?_*"),
        ],
    )
    def test_get_regex(self, fmt: str, expected_rgx: str) -> None:
        """Some hand-crafted examples."""
        fmt_obj = Format.from_string(fmt)
        assert fmt_obj.get_regex() == expected_rgx

    @pytest.mark.parametrize(
        "fmt,expected_rgx",
        [
            ("d", r"(-?)(\d+)"),
            ("+05d", r"([+-])0*(\d+)"),
            ("_<5d", r"(-?)(\d+)_*"),
            ("_<d", r"(-?)(\d+)"),
            (".1f", r"(-?)(\d+\.\d+)"),
            (" <4.2f", r"(-?)(\d+\.\d+)\ *"),
            (".4_f", r"(-?)(\d+\.(?:\d{3}_)*\d\d?\d?)"),
            (".2E", r"(-?)(\d\.\d+E[+-]\d{2,3})"),
            ("+.1E", r"([+-])(\d\.\d+E[+-]\d{2,3})"),
            ("s", r"(.*?)"),
            ("_^5s", r"_*(.*?)_*"),
        ],
    )
    def test_get_regex_capture(self, fmt: str, expected_rgx: str) -> None:
        """Some hand-crafted examples."""
        fmt_obj = Format.from_string(fmt)
        assert fmt_obj.get_regex(capture=True) == expected_rgx

    @given(*StFormat.format_and_value())
    def test_regex_match(self, ref: FormatSpecsDrawn, value: Any) -> None:
        """The regex matches a formatted number."""
        fmt = Format.from_string(ref.format_string)

        string = fmt.format(value)
        pattern = fmt.get_regex()
        m = re.fullmatch(pattern, string)
        assert m is not None, f"Could not parse '{string}' with regex '{pattern}'"

    @pytest.mark.parametrize(
        "format_string", ["d", "01d", "05d", " 2d", "a^3d", "a>7d", ",d"]
    )
    @pytest.mark.parametrize("value", [-9999, -1, 0, 1, 9999])
    def test_parse_back_int(self, format_string: str, value: Any) -> None:
        """Round trip: value -> formatted -> parsed."""
        fmt = Format.from_string(format_string)

        string = fmt.format(value)
        parsed = fmt.parse(string)
        assert value == parsed

    @pytest.mark.parametrize(
        "format_string",
        [
            "f",
            "05f",
            "05.4f",
            " #2f",
            "a>7f",
            pytest.param(
                ",.4_f",
                marks=pytest.mark.skipif(
                    sys.version_info < (3, 14),
                    reason="precision grouping not available",
                ),
            ),
            "e",
            ".4e",
        ],
    )
    @pytest.mark.parametrize("value", [-9999.0, -1.0, 0.0001, 0.0, 0.0001, 1.0, 9999.0])
    def test_parse_back_float(self, format_string: str, value: Any) -> None:
        """Round trip: value -> formatted -> parsed."""
        fmt = Format.from_string(format_string)

        string = fmt.format(value)
        parsed = fmt.parse(string)
        assert value == parsed

    @pytest.mark.parametrize("format_string", ["s", "_^7s", "_<s"])
    def test_parse_back_str(self, format_string: str) -> None:
        """Round trip: value -> formatted -> parsed."""
        fmt = Format.from_string(format_string)

        value = "abc"
        string = fmt.format(value)
        parsed = fmt.parse(string)
        assert value == parsed

    @given(*StFormat.format_and_value())
    def test_parse_back_hp(self, ref: FormatSpecsDrawn, value: Any) -> None:
        """Round trip: value -> formatted -> parsed."""
        fmt = Format.from_string(ref.format_string)

        string = fmt.format(value)
        parsed = fmt.parse(string)
        assert value == parsed

    @pytest.mark.parametrize(
        "format_string", ["d", "+05d", "_<5d", "_<d", ".1f", ".2E", "+.1E"]
    )
    def test_bad_match(self, format_string: str) -> None:
        fmt = Format.from_string(format_string)
        rgx = fmt.get_regex()
        assert re.fullmatch(rgx, "wrong") is None

    @pytest.mark.parametrize(
        "format_string", ["d", "+05d", "_<5d", "_<d", ".1f", ".2E", "+.1E"]
    )
    def test_bad_parse(self, format_string: str) -> None:
        fmt = Format.from_string(format_string)
        with pytest.raises(ValueError):
            fmt.parse("unparsable")
