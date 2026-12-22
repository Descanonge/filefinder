"""Test group features."""

import datetime as dt
import logging
from typing import Any

import pytest
from _pytest.logging import LogCaptureFixture
from hypothesis import given
from lib import assert_fixed, assert_log_record, assert_unfixed
from lib.format_generation import FormatSpecsDrawn, StFormat
from lib.group_generation import (
    GroupSpecsDrawn,
    GroupValue,
    GroupValues,
    StGroup,
    examples,
)

from filefinder.date_elements import DATE_ELEMENTS
from filefinder.group import (
    BoolGroup,
    DateGroup,
    EnumGroup,
    FormatGroup,
    Group,
    GroupList,
    GroupParseError,
    GroupSpecs,
    make_date_groups,
)


def test_make_date_groups() -> None:
    assert make_date_groups("%Y%m%d%j%F") == "%(Y)%(m)%(d)%(j)%(F)"
    assert (
        make_date_groups("%Y%m%d%j%F", name="a")
        == "%(Y:date=a)%(m:date=a)%(d:date=a)%(j:date=a)%(F:date=a)"
    )
    assert make_date_groups("%Y%m%dT%H:%M:%S") == "%(Y)%(m)%(d)T%(H):%(M):%(S)"


class TestGroupSpecsParsing:
    def test_name_only(self) -> None:
        specs = GroupSpecs.from_string("foo")
        assert specs.name == "foo"
        assert specs.fmt is None
        assert specs.bool is None
        assert specs.enum is None
        assert specs.rgx is None
        assert specs.pre is None
        assert specs.post is None
        assert specs.opt is False
        assert specs.date_name is None
        assert specs.date_element is None

    def test_each_spec(self) -> None:
        specs = GroupSpecs.from_string("foo:fmt=04d")
        assert specs.fmt == "04d"
        specs = GroupSpecs.from_string("foo:rgx=[a-z]+")
        assert specs.rgx == "[a-z]+"
        specs = GroupSpecs.from_string("foo:pre=abc")
        assert specs.pre == "abc"
        specs = GroupSpecs.from_string("foo:post=xyz")
        assert specs.post == "xyz"
        specs = GroupSpecs.from_string("foo:opt")
        assert specs.opt is True

    def test_any_order(self) -> None:
        specs = GroupSpecs.from_string("param:fmt=04d:opt:pre=_")
        assert specs.name == "param"
        assert specs.fmt == "04d"
        assert specs.opt is True
        assert specs.pre == "_"
        specs2 = GroupSpecs.from_string("param:pre=_:opt:fmt=04d")
        assert specs2.fmt == specs.fmt
        assert specs2.opt == specs.opt
        assert specs2.pre == specs.pre

    def test_bool_spec(self) -> None:
        specs = GroupSpecs.from_string("foo:bool=good:bad")
        assert specs.bool == {True: "good", False: "bad"}
        # false option may be omitted when empty
        specs = GroupSpecs.from_string("foo:bool=_special")
        assert specs.bool == {True: "_special", False: ""}

    def test_enum_spec(self) -> None:
        specs = GroupSpecs.from_string("foo:enum=SST|SSH|u")
        assert specs.enum == ["SST", "SSH", "u"]

    @pytest.mark.parametrize(
        "definition",
        [
            # no name
            "",
            ":fmt=08d",
            # argument given to a flag
            "bad:opt=stuff",
            # unknown property
            "bad:discard=stuff",
            "bad:optional",
            "bad:format=02d",
            # empty value
            "bad:fmt=",
            "bad:bool=",
            "bad:enum=",
            "bad:date=",
            "bad:rgx=",
            "bad:pre=:opt",
            "bad:post=",
            # duplicate spec
            "bad:opt:fmt=02d:opt",
            "bad:rgx=foo:rgx=bar",
            "bad:opt:rgx=bar:opt:opt",
        ],
    )
    def test_bad_definitions(self, definition: str) -> None:
        with pytest.raises(GroupParseError):
            GroupSpecs.from_string(definition)

    def test_bad_date_definition(self) -> None:
        with pytest.raises(KeyError):
            GroupSpecs.from_string("bad:date=start")

    @given(ref=StGroup.group())
    @examples.test
    def test_hp(self, ref: GroupSpecsDrawn) -> None:
        specs = GroupSpecs.from_string(ref.definition)
        assert specs.name == ref.name

        if "bool" in ref:
            assert specs.bool == ref.options
        else:
            assert specs.bool is None

        if "enum" in ref:
            assert specs.enum == ref.enum_elts
        else:
            assert specs.enum is None

        for key in ["fmt", "rgx", "pre", "post"]:
            if key in ref:
                assert getattr(specs, key) == getattr(ref, key)
            else:
                assert getattr(specs, key) is None

        assert specs.opt == ("opt" in ref)

        # str does not fail
        str(specs)

    @pytest.mark.parametrize(
        "definition,expected_dict",
        [
            (
                "foo:fmt=04d:pre=_:opt",
                {"name": "foo", "fmt": "04d", "pre": "_", "opt": True},
            ),
            (
                "foo:bool=a:b",
                {"name": "foo", "bool": {True: "a", False: "b"}, "opt": False},
            ),
            (
                "foo:bool=a",
                {"name": "foo", "bool": {True: "a", False: ""}, "opt": False},
            ),
            ("foo:enum=a|b|c", {"name": "foo", "enum": ["a", "b", "c"], "opt": False}),
        ],
    )
    def test_repr(self, definition: str, expected_dict: dict) -> None:
        specs = GroupSpecs.from_string(definition)
        assert repr(specs) == repr(expected_dict)

    def test_log(self, caplog: LogCaptureFixture) -> None:
        definition = "foo:fmt=04d:pre=_:opt"
        expected = repr({"name": "foo", "fmt": "04d", "pre": "_", "opt": True})

        caplog.set_level(logging.DEBUG)
        GroupSpecs.from_string(definition)

        assert_log_record(
            caplog,
            f"Parsed group definition '{definition}' to specs {expected}.",
            "DEBUG",
        )


class TestGroupFromString:
    def test_plain_name_is_fmt_group_matching_anything(self) -> None:
        grp = Group.from_string("foo")
        assert isinstance(grp, FormatGroup)
        assert not isinstance(grp, DateGroup)
        assert grp.name == "foo"
        assert grp.format_obj.format_string == "s"
        assert grp.regex == ".*?"
        assert grp.optional is False

    def test_only_regex(self) -> None:
        grp = Group.from_string("foo:rgx=a")
        assert isinstance(grp, FormatGroup)
        assert grp.name == "foo"
        assert grp.format_obj.format_string == "s"
        assert grp.regex == "a"
        assert grp.optional is False

    def test_fmt_group(self) -> None:
        grp = Group.from_string("param:fmt=04d")
        assert isinstance(grp, FormatGroup)
        assert not isinstance(grp, DateGroup)
        assert grp.format_obj.format_string == "04d"
        assert grp.regex == r"-?0*\d+"

    @given(fmt=StFormat.format(for_pattern=True))
    def test_fmt_group_hp(self, fmt: FormatSpecsDrawn) -> None:
        definition = f"foo:fmt={fmt.format_string}"
        grp = Group.from_string(definition)
        assert isinstance(grp, FormatGroup)
        assert grp.format_obj.format_string == fmt.format_string

    def test_bool_group(self) -> None:
        grp = Group.from_string("is_good:bool=good:bad")
        assert isinstance(grp, BoolGroup)
        assert grp.options == {True: "good", False: "bad"}
        assert grp.regex == "good|bad"

    def test_bool_group_single_option(self) -> None:
        grp = Group.from_string("special:bool=_special")
        assert isinstance(grp, BoolGroup)
        assert grp.options == {True: "_special", False: ""}
        assert grp.regex == "_special|"

    def test_enum_group(self) -> None:
        grp = Group.from_string("var:enum=SST|SSH|u")
        assert isinstance(grp, EnumGroup)
        assert grp.enum == ["SST", "SSH", "u"]
        assert grp.regex == "SST|SSH|u"

    @pytest.mark.parametrize(
        "definition,name,date_name,element_key,expected_rgx,expected_fmt",
        [
            ("Y", "Y", "date", "Y", r"\d{4}", "04d"),
            ("m", "m", "date", "m", r"\d\d", "02d"),
            ("d", "d", "date", "d", r"\d\d", "02d"),
            ("F", "F", "date", "F", r"\d{4}-\d\d-\d\d", "s"),
            ("x", "x", "date", "x", r"\d{8}", "s"),
            ("T", "T", "date", "T", r"\d{6}", "s"),
            ("Y:date=start", "start__Y", "start", "Y", r"\d{4}", "04d"),
            ("m:date=start", "start__m", "start", "m", r"\d\d", "02d"),
        ],
    )
    def test_date_groups(
        self,
        definition: str,
        name: str,
        date_name: str,
        element_key: str,
        expected_rgx: str,
        expected_fmt: str,
    ) -> None:
        grp = Group.from_string(definition)
        assert isinstance(grp, DateGroup)
        assert grp.name == name
        assert grp.date_name == date_name
        assert grp.date_element is DATE_ELEMENTS[element_key]
        # defaults come from the date element unless overridden
        assert grp.regex == expected_rgx
        assert grp.format_obj.format_string == expected_fmt

    def test_all_registered_date_elements(self) -> None:
        for element in DATE_ELEMENTS.values():
            grp = Group.from_string(element.key)
            assert isinstance(grp, DateGroup)
            assert grp.date_name == "date"
            assert grp.regex == element.regex
            assert grp.format_obj.format_string == element.fmt

    def test_bool_options_are_escaped(self) -> None:
        grp = Group.from_string("foo:bool=a.b:c+")
        assert grp.regex == r"a\.b|c\+"

    def test_enum_options_are_escaped(self) -> None:
        grp = Group.from_string("foo:enum=a.b|c+")
        assert grp.regex == r"a\.b|c\+"
        assert grp.get_regex() == r"(a\.b|c\+)"

    def test_prefix_suffix(self) -> None:
        grp = Group.from_string("foo:pre=pre:post=post")
        assert grp.prefix == "pre"
        assert grp.suffix == "post"

    def test_custom_regex_overrides_fmt(self) -> None:
        grp = Group.from_string("foo:fmt=04d:rgx=custom")
        assert isinstance(grp, FormatGroup)
        assert grp.regex == "custom"
        assert grp.format_obj.format_string == "04d"

    def test_custom_regex_overrides_bool(self) -> None:
        grp = Group.from_string("foo:bool=a:b:rgx=custom")
        assert isinstance(grp, BoolGroup)
        assert grp.regex == "custom"
        assert grp.options == {True: "a", False: "b"}

    def test_custom_regex_overrides_enum(self) -> None:
        grp = Group.from_string("foo:enum=a|b|c:rgx=custom")
        assert isinstance(grp, EnumGroup)
        assert grp.regex == "custom"
        assert grp.enum == ["a", "b", "c"]

    def test_custom_format_and_regex_overrides_date(self) -> None:
        grp = Group.from_string("Y:rgx=foo")
        assert isinstance(grp, DateGroup)
        assert grp.regex == "foo"
        assert grp.format_obj.format_string == "04d"  # fmt default is kept

        grp = Group.from_string("Y:fmt=08d")
        assert isinstance(grp, DateGroup)
        assert grp.format_obj.format_string == "08d"
        assert grp.regex == r"-?0*\d+"  # regex generated from the custom fmt

        grp = Group.from_string("Y:rgx=foo:fmt=s")
        assert isinstance(grp, DateGroup)
        assert grp.regex == "foo"
        assert grp.format_obj.format_string == "s"

    @pytest.mark.parametrize(
        "definition",
        [
            "Y:enum=a",  # enum not allowed on a date group
            "Y:bool=a",  # bool not allowed on a date group
            "foo:bool=a:fmt=d",  # fmt not allowed on a bool group
            "foo:enum=a:bool=b",  # bool not allowed on an enum group
            "foo:enum=a:fmt=d",  # fmt not allowed on an enum group
            "foo:bool=a:enum=b",  # mutually exclusive properties
        ],
    )
    def test_conflicting_specs(self, definition: str) -> None:
        with pytest.raises(GroupParseError):
            Group.from_string(definition)

    def test_bool_group_default_false_option(self) -> None:
        grp = BoolGroup("foo", options={True: "y"})
        assert grp.options == {True: "y", False: ""}
        assert grp.regex == "y|"

    def test_bool_group_invalid_options(self) -> None:
        with pytest.raises(GroupParseError):
            BoolGroup("foo", options={"not a bool": "x"})  # pyrefly: ignore[bad-assignment]

    @pytest.mark.parametrize(
        "definition,expected",
        [
            ("foo:fmt=05d", "FormatGroup[foo:05d]"),
            ("Y", "DateGroup[Y:04d]"),
            ("Y:fmt=d", "DateGroup[Y:d]"),
            ("foo:bool=a:b", "BoolGroup[foo:a|b]"),
            ("foo:bool=a", "BoolGroup[foo:a|]"),
            ("foo:enum=a|b|c", "EnumGroup[foo:a|b|c]"),
        ],
    )
    def test_repr(self, definition: str, expected: str) -> None:
        group = Group.from_string(definition)
        assert repr(group) == expected


class TestRegex:
    """Regex produced by get_regex."""

    @pytest.mark.parametrize(
        "definition,expected_rgx",
        [
            ("foo:fmt=d", r"(-?\d+)"),
            ("foo:fmt=s", r"(.*?)"),
            ("foo:fmt=.1f", r"(-?\d+\.\d{1})"),
            ("foo:bool=a.:b", r"(a\.|b)"),
            ("foo:enum=a.|b|c", r"(a\.|b|c)"),
            ("foo:rgx=[a-z]+", "([a-z]+)"),
            ("m", r"(\d\d)"),
        ],
    )
    def test_unfixed(self, definition: str, expected_rgx: str) -> None:
        assert Group.from_string(definition).get_regex() == expected_rgx

    @given(fmt=StFormat.format(for_pattern=True))
    def test_fmt_group_hp(self, fmt: FormatSpecsDrawn) -> None:
        definition = f"foo:fmt={fmt.format_string}"
        grp = Group.from_string(definition)
        assert isinstance(grp, FormatGroup)
        assert grp.format_obj.format_string == fmt.format_string
        assert grp.get_regex() == f"({fmt.get_regex()})"

    @pytest.mark.parametrize(
        "definition,expected_rgx",
        [
            ("foo:opt", "(.*?)?"),
            ("foo:fmt=d:opt", r"(-?\d+)?"),
            ("foo:fmt=d:opt:pre=_", r"(_(?:-?\d+))?"),
            ("foo:bool=a:b:opt", r"(a|b)?"),
            ("foo:bool=a:b:opt:pre=.", r"(\.(?:a|b))?"),
            ("foo:enum=a|b|c:opt", r"(a|b|c)?"),
            ("foo:enum=a|b|c:opt:pre=.", r"(\.(?:a|b|c))?"),
            ("m:opt", r"(\d\d)?"),
            ("m:opt:pre=.", r"(\.(?:\d\d))?"),
        ],
    )
    def test_unfixed_optional(self, definition: str, expected_rgx: str) -> None:
        assert Group.from_string(definition).get_regex() == expected_rgx

    @given(ref=StGroup.group(include=["opt"]))
    def test_unfixed_optional_hp(self, ref: GroupSpecsDrawn) -> None:
        grp_opt = Group.from_string(ref.definition)
        ref.ordered_specs.remove("opt")
        ref.opt = False
        grp = Group.from_string(ref.definition)

        assert grp_opt.regex == grp.regex
        assert grp_opt.get_regex() == f"{grp.get_regex()}?"

    @pytest.mark.parametrize(
        "definition,expected_rgx",
        [
            ("foo:pre=.", r"(\.(?:.*?))"),
            ("foo:post=+", r"((?:.*?)\+)"),
            ("foo:pre=.:post=+", r"(\.(?:.*?)\+)"),
            ("foo:fmt=d:pre=.", r"(\.(?:-?\d+))"),
            ("foo:fmt=d:post=+", r"((?:-?\d+)\+)"),
            ("foo:fmt=d:pre=.:post=+", r"(\.(?:-?\d+)\+)"),
            ("foo:bool=a:b:pre=.", r"(\.(?:a|b))"),
            ("foo:bool=a:b:post=+", r"((?:a|b)\+)"),
            ("foo:bool=a:b:pre=.:post=+", r"(\.(?:a|b)\+)"),
            ("foo:enum=a|b|c:pre=.", r"(\.(?:a|b|c))"),
            ("foo:enum=a|b|c:post=+", r"((?:a|b|c)\+)"),
            ("foo:enum=a|b|c:pre=.:post=+", r"(\.(?:a|b|c)\+)"),
            ("m:pre=.", r"(\.(?:\d\d))"),
            ("m:post=+", r"((?:\d\d)\+)"),
            ("m:pre=.:post=+", r"(\.(?:\d\d)\+)"),
        ],
    )
    def test_unfixed_prefix(self, definition: str, expected_rgx: str) -> None:
        assert Group.from_string(definition).get_regex() == expected_rgx

    def test_dates(self) -> None:
        for elt in DATE_ELEMENTS.values():
            grp = Group.from_string(elt.key)
            assert grp.get_regex() == f"({elt.regex})"

    @pytest.mark.parametrize(
        "definition,expected_rgx",
        [
            ("Y:fmt=08d", r"(-?0*\d+)"),
            ("F:fmt=.2f", r"(-?\d+\.\d{2})"),
            ("s:fmt=s", r"(.*?)"),
            ("m:fmt=04d:opt", r"(-?0*\d+)?"),
            ("m:fmt=04d:opt:pre=.", r"(\.(?:-?0*\d+))?"),
            ("m:fmt=04d:post=.", r"((?:-?0*\d+)\.)"),
        ],
    )
    def test_dates_custom_fmt(self, definition: str, expected_rgx: str) -> None:
        grp = Group.from_string(definition)
        assert grp.get_regex() == expected_rgx

    @pytest.mark.parametrize(
        "definition,expected_rgx",
        [
            ("Y:fmt=08d:rgx=a+", r"(a+)"),
            ("m:fmt=s:opt:rgx=a+", r"(a+)?"),
            ("m:fmt=04d:opt:pre=.:rgx=a+", r"(\.(?:a+))?"),
            ("m:fmt=04d:post=.:rgx=a+", r"((?:a+)\.)"),
        ],
    )
    def test_dates_custom_fmt_and_rgx(self, definition: str, expected_rgx: str) -> None:
        grp = Group.from_string(definition)
        assert grp.get_regex() == expected_rgx

    @pytest.mark.parametrize(
        "definition,value,expected_rgx",
        [
            ("foo:fmt=02d", 1, "(01)"),
            ("foo:fmt=02d", [1, 20, 3], "(01|20|03)"),
            ("foo:fmt=.1f:pre=.", 0.5, r"(\.(?:0\.5))"),
            ("foo:fmt=.1f:pre=.", [0.5, 1.5], r"(\.(?:0\.5|1\.5))"),
            ("foo:fmt=s", "b+", r"(b\+)"),
            ("foo:fmt=s", ["b+"], r"(b\+)"),
            ("foo:bool=a:b+", True, r"(a)"),
            ("foo:bool=a:b+", [False, True], r"(b\+|a)"),
            ("foo:bool=a:b+", [True, False], r"(a|b\+)"),
            ("foo:enum=a|b+|c", "b+", r"(b\+)"),
            ("foo:enum=a|b+|c", ["b+", "c"], r"(b\+|c)"),
            ("m", 1, "(01)"),
            ("m", [1, 11], "(01|11)"),
        ],
    )
    def test_fixed_value(self, definition: str, value: Any, expected_rgx: str) -> None:
        grp = Group.from_string(definition)
        grp.fix(value)
        assert grp.get_regex() == expected_rgx

    @pytest.mark.parametrize(
        "definition,value,expected_rgx",
        [
            ("foo:fmt=02d:opt", 1, "(01)"),
            ("foo:fmt=02d:opt", [1, 20, 3], "(01|20|03)"),
            ("foo:fmt=02d:opt:pre=_", 2, "(_(?:02))"),
            ("foo:fmt=02d:opt:pre=_", [2, 3], "(_(?:02|03))"),
            ("foo:bool=a:b+:opt", True, r"(a)"),
            ("foo:bool=a:b+:opt", [True, False], r"(a|b\+)"),
            ("foo:bool=a:b+:opt:post=.", True, r"((?:a)\.)"),
            ("foo:bool=a:b+:opt:post=.", [True, False], r"((?:a|b\+)\.)"),
            ("foo:enum=a|b+|c:opt", "b+", r"(b\+)"),
            ("foo:enum=a|b+|c:opt", ["a", "b+"], r"(a|b\+)"),
            ("m:opt", 1, "(01)"),
            ("m:opt", [1, 11], "(01|11)"),
        ],
    )
    def test_fixed_optional_not_none(
        self, definition: str, value: Any, expected_rgx: str
    ) -> None:
        grp = Group.from_string(definition)
        grp.fix(value)
        assert grp.get_regex() == expected_rgx

    @pytest.mark.parametrize(
        "definition",
        [
            ("foo:fmt=02d:opt"),
            ("foo:fmt=02d:opt:pre=_"),
            ("foo:fmt=s:opt"),
            ("foo:bool=a:b+:opt"),
            ("foo:bool=a:b+:pre=.:opt"),
            ("foo:bool=a:b+:opt"),
            ("foo:enum=a|b+|c:opt"),
            ("foo:enum=a|b+|c:opt:pre=."),
            ("m:opt"),
            ("m:opt"),
            ("m:pre=.:opt"),
        ],
    )
    def test_fixed_only_none(self, definition: str) -> None:
        grp = Group.from_string(definition)
        grp.fix(None)
        assert grp.get_regex() == "()"

        grp.unfix()
        grp.fix([None, None])
        assert grp.get_regex() == "()"

    @pytest.mark.parametrize(
        "definition,value,expected_rgx",
        [
            ("foo:fmt=02d:opt", [1, 20, None], "(01|20)?"),
            ("foo:fmt=02d:opt", [1, None], "(01)?"),
            ("foo:fmt=02d:opt:pre=_", [1, 20, None], "(_(?:01|20))?"),
            ("foo:bool=a:b+:opt", [True, None], "(a)?"),
            ("foo:bool=a:b+:opt", [True, False, None], r"(a|b\+)?"),
            ("foo:bool=a:b+:pre=.:opt", [None, True], r"(\.(?:a))?"),
            ("foo:bool=a:b+:pre=.:opt", [True, None, False], r"(\.(?:a|b\+))?"),
            ("foo:enum=a|b+|c:opt", ["c", "b+", None], r"(c|b\+)?"),
            ("m:opt", [1, None], "(01)?"),
            ("m:opt:pre=.", [1, None, 2], r"(\.(?:01|02))?"),
        ],
    )
    def test_fixed_any_none(
        self, definition: str, value: Any, expected_rgx: str
    ) -> None:
        grp = Group.from_string(definition)
        grp.fix(value)
        assert grp.get_regex() == expected_rgx

    @pytest.mark.parametrize(
        "definition",
        [
            "foo:fmt=02d",
            "foo:fmt=02d:opt",
            "foo:fmt=02d:opt:pre=_",
            "foo:fmt=02d:post=_",
            "foo:bool=a:b",
            "foo:bool=a:b:pre=_",
            "foo:bool=a:b:pre=_:opt",
            "foo:enum=a|b|c",
            "foo:enum=a|b|c:pre=_",
            "foo:enum=a|b|c:opt",
            "Y",
            "Y:opt",
            "Y:opt:pre=_",
        ],
    )
    def test_fixed_regex(self, definition: str) -> None:
        grp = Group.from_string(definition)
        grp.fix(".custom.", regex=True)
        assert grp.get_regex() == "(.custom.)"

        grp.unfix()
        grp.fix(["a.", "b.", "c."], regex=True)
        assert grp.get_regex() == "(a.|b.|c.)"

    @given(ref=StGroup.group())
    def test_fixed_regex_hp(self, ref: GroupSpecsDrawn) -> None:
        grp = Group.from_string(ref.definition)

        grp.fix(".custom.", regex=True)
        assert grp.get_regex() == "(.custom.)"

        grp.unfix()
        grp.fix(["a.", "b.", "c."], regex=True)
        assert grp.get_regex() == "(a.|b.|c.)"


class TestFixUnfix:
    @pytest.mark.parametrize(
        "definition,value",
        [
            ("foo:fmt=02d", 1),
            ("foo:fmt=02d:pre=.", 1),
            ("foo:fmt=02d:opt", 1),
            ("foo:fmt=02d:opt", None),
            ("foo:fmt=.1f:pre=.", 0.5),
            ("foo:fmt=s", "b+"),
            ("foo:bool=a:b+", True),
            ("foo:enum=a|b+|c", "b+"),
            ("m", 1),
        ],
    )
    def test_fix_value(self, definition: str, value: Any) -> None:
        grp = Group.from_string(definition)
        grp.fix(value)
        assert_fixed(grp, value, "value")

    @given(ref=StGroup.group_value())
    def test_fix_value_hp(self, ref: GroupValue) -> None:
        grp = Group.from_string(ref.definition)
        grp.fix(ref.value)
        assert_fixed(grp, ref.value, "value")

    @pytest.mark.parametrize(
        "definition,value",
        [
            ("foo:fmt=02d", [1]),
            ("foo:fmt=02d", [1, 20, 3]),
            ("foo:fmt=02d:pre=.", [1, 20, 3]),
            ("foo:fmt=02d:opt", [1, 20, 3]),
            ("foo:fmt=02d:opt", [None]),
            ("foo:fmt=02d:opt", [None, None]),
            ("foo:fmt=02d:opt", [None, 20, 3]),
            ("foo:fmt=.1f:pre=.", [0.5, 1.72]),
            ("foo:fmt=s", ["a", "b+", "c"]),
            ("foo:bool=a:b+", [True]),
            ("foo:bool=a:b+", [False, True]),
            ("foo:enum=a|b+|c", ["c"]),
            ("foo:enum=a|b+|c", ["b+", "c"]),
            ("m", [1, 2]),
        ],
    )
    def test_fix_list_value(self, definition: str, value: Any) -> None:
        grp = Group.from_string(definition)
        grp.fix(value)
        assert_fixed(grp, value, "list_value")
        assert grp._fix == ("list_value", value)

    @given(ref=StGroup.group_values(min_n_value=1))
    def test_fix_list_value_hp(self, ref: GroupValues) -> None:
        grp = Group.from_string(ref.definition)
        grp.fix(ref.values)
        assert_fixed(grp, ref.values, "list_value")

    @pytest.mark.parametrize(
        "definition",
        [
            "foo:fmt=02d",
            "foo:fmt=02d:pre=.",
            "foo:fmt=02d:opt",
            "foo:fmt=s",
            "foo:fmt=.1f:pre=.",
            "foo:bool=a:b+",
            "foo:enum=a|b+|c",
            "m",
        ],
    )
    def test_fix_regex(self, definition: str) -> None:
        grp = Group.from_string(definition)
        grp.fix(".custom.", regex=True)
        assert_fixed(grp, ".custom.", "regex")

    @given(ref=StGroup.group())
    def test_fix_regex_hp(self, ref: GroupSpecsDrawn) -> None:
        grp = Group.from_string(ref.definition)
        grp.fix(".custom.", regex=True)
        assert_fixed(grp, ".custom.", "regex")

    @pytest.mark.parametrize(
        "definition",
        [
            "foo:fmt=02d",
            "foo:fmt=02d:pre=.",
            "foo:fmt=02d:opt",
            "foo:fmt=s",
            "foo:fmt=.1f:pre=.",
            "foo:bool=a:b+",
            "foo:enum=a|b+|c",
            "m",
        ],
    )
    def test_fix_list_regex(self, definition: str) -> None:
        grp = Group.from_string(definition)

        grp.fix([".custom."], regex=True)
        assert_fixed(grp, [".custom."], "list_regex")

        grp.unfix()
        grp.fix([".custom."], regex=True)
        assert_fixed(grp, [".custom."], "list_regex")

        grp.unfix()
        grp.fix([".a.", ".b."], regex=True)
        assert_fixed(grp, [".a.", ".b."], "list_regex")

    @given(ref=StGroup.group())
    def test_fix_list_regex_hp(self, ref: GroupSpecsDrawn) -> None:
        grp = Group.from_string(ref.definition)

        grp.fix([".custom."], regex=True)
        assert_fixed(grp, [".custom."], "list_regex")

        grp.unfix()
        grp.fix([".custom."], regex=True)
        assert_fixed(grp, [".custom."], "list_regex")

        grp.unfix()
        grp.fix([".a.", ".b."], regex=True)
        assert_fixed(grp, [".a.", ".b."], "list_regex")

    @pytest.mark.parametrize(
        "definition",
        ["foo:fmt=02d", "foo:bool=a:b+:pre=.", "foo:enum=a|b|c"],
    )
    def test_fix_none_requires_optional(self, definition: str) -> None:
        grp = Group.from_string(definition)
        with pytest.raises(TypeError):
            grp.fix(None)

    def test_fix_empty_list(self) -> None:
        grp = Group.from_string("foo:fmt=02d")
        with pytest.raises(ValueError):
            grp.fix([])

    @pytest.mark.parametrize(
        "definition",
        ["foo:fmt=02d", "foo:bool=a:b+:pre=.", "foo:enum=a|b|c:opt", "Y"],
    )
    def test_fix_regex_requires_str(self, definition: str) -> None:
        grp = Group.from_string(definition)
        with pytest.raises(TypeError):
            grp.fix(5, regex=True)
        with pytest.raises(TypeError):
            grp.fix(None, regex=True)
        with pytest.raises(TypeError):
            grp.fix(["a.", 0], regex=True)

    def test_fix_bool_requires_bool(self) -> None:
        grp = Group.from_string("foo:bool=a:b")
        with pytest.raises(TypeError):
            grp.fix("str not allowed")
        with pytest.raises(TypeError):
            grp.fix([True, "str not allowed"])

    def test_fix_enum_not_in_enumeration(self) -> None:
        grp = Group.from_string("foo:enum=a|b")
        with pytest.raises(KeyError):
            grp.fix("not registered")
        with pytest.raises(KeyError):
            grp.fix(["a", "not registered"])
        with pytest.raises(TypeError):
            grp.fix(3)
        with pytest.raises(TypeError):
            grp.fix(["a", 3])

    @pytest.mark.parametrize(
        "definition,value",
        [
            ("Y", 2012),
            ("F", "2012-05-03"),
            ("Y:date=start", 2012),
            ("F:date=end", "2012-05-03"),
        ],
    )
    def test_fix_date_group_with_datetime(self, definition: str, value: Any) -> None:
        grp = Group.from_string(definition)
        grp.fix(dt.datetime(2012, 5, 3))
        assert_fixed(grp, value, "value")

        grp.unfix()
        grp.fix(dt.date(2012, 5, 3))
        assert_fixed(grp, value, "value")

    def test_fix_date_group_with_list_of_dates(self) -> None:
        grp = Group.from_string("m")
        grp.fix([dt.date(2000, 1, 15), dt.date(2001, 2, 20)])
        assert_fixed(grp, [1, 2], "list_value")

    def test_consecutive_fixes_overwrite(self) -> None:
        grp = Group.from_string("foo:fmt=d")
        grp.fix(1)
        assert_fixed(grp, 1, "value")
        grp.fix(2)
        assert_fixed(grp, 2, "value")
        grp.fix([2, 3])
        assert_fixed(grp, [2, 3], "list_value")
        grp.fix("custom", regex=True)
        assert_fixed(grp, "custom", "regex")
        grp.fix(1)
        assert_fixed(grp, 1, "value")

    def test_unfix(self) -> None:
        grp = Group.from_string("foo:fmt=d")
        grp.fix(1)
        grp.unfix()
        assert_unfixed(grp)
        assert grp.get_regex() == r"(-?\d+)"
        grp.fix(2)
        assert_fixed(grp, 2, "value")


class TestParse:
    @pytest.mark.parametrize(
        "definition,string,value",
        [
            ("foo:fmt=04d", "0012", 12),
            ("foo:fmt=d", "-5", -5),
            ("foo:fmt=.1f", "2.5", 2.5),
            ("foo:fmt=s", "abc", "abc"),
        ],
    )
    def test_parse_fmt(self, definition: str, string: str, value: Any) -> None:
        grp = Group.from_string(definition)
        assert grp.parse(string) == value

    def test_parse_fmt_invalid(self) -> None:
        with pytest.raises(ValueError):
            Group.from_string("foo:fmt=d").parse("abc")

    def test_parse_bool(self) -> None:
        grp = Group.from_string("foo:bool=a:b")
        assert grp.parse("a") is True
        assert grp.parse("b") is False

        grp = Group.from_string("foo:bool=a")
        assert grp.parse("a") is True
        assert grp.parse("") is False
        with pytest.raises(ValueError):
            grp.parse("x")

    def test_parse_enum(self) -> None:
        grp = Group.from_string("foo:enum=a|b")
        assert grp.parse("a") == "a"
        assert grp.parse("b") == "b"
        with pytest.raises(ValueError):
            grp.parse("c")

    @pytest.mark.parametrize(
        "definition,string,value",
        [
            ("idx:fmt=d:pre=_:opt", "_5", 5),
            ("foo:fmt=s:post=.", "a.", "a"),
            ("foo:enum=a:pre=_", "_a", "a"),
            ("foo:bool=a:pre=_", "_a", True),
        ],
    )
    def test_parse_removes_prefix_suffix(
        self, definition: str, string: str, value: Any
    ) -> None:
        grp = Group.from_string(definition)
        assert grp.parse(string) == value

    def test_parse_date_group(self) -> None:
        assert Group.from_string("Y").parse("2012") == 2012
        assert Group.from_string("m:date=start:pre=_").parse("_05") == 5
        assert Group.from_string("F").parse("2012-05-03") == "2012-05-03"


class TestFormat:
    @pytest.mark.parametrize(
        "definition,value,string",
        [
            ("foo:fmt=04d", 12, "0012"),
            ("foo:fmt=.1f", 2.5, "2.5"),
            ("foo:fmt=s", "abc", "abc"),
            ("foo:bool=a:b", True, "a"),
            ("foo:bool=a:b", False, "b"),
            ("foo:enum=a|b", "a", "a"),
            ("Y", 850, "0850"),
            ("f", 123, "000123"),
            ("F", "2020-01-01", "2020-01-01"),
            ("m", 1, "01"),
        ],
    )
    @pytest.mark.parametrize("opt", [False, True])
    @pytest.mark.parametrize("pre", [None, "_"])
    @pytest.mark.parametrize("post", [None, "."])
    def test_format(
        self,
        definition: str,
        value: Any,
        string: str,
        opt: bool,
        pre: str | None,
        post: str | None,
    ) -> None:
        if opt:
            definition += ":opt"
        if pre is not None:
            definition += f":pre={pre}"
        if post is not None:
            definition += f":post={post}"

        grp = Group.from_string(definition)
        assert grp.format(value) == string

    @pytest.mark.parametrize(
        "definition,value,string",
        [
            ("Y:fmt=d", 850, "850"),
            ("f:fmt=s", "a+", "a+"),
            ("m:fmt=03d", 1, "001"),
            ("Y:fmt=d:rgx=a.", 850, "850"),
        ],
    )
    def test_format_date_custom_fmt(
        self, definition: str, value: Any, string: str
    ) -> None:
        grp = Group.from_string(definition)
        assert grp.format(value) == string

    def test_format_wrong_fmt_type(self) -> None:
        with pytest.raises(TypeError):
            Group.from_string("foo:bool=a:b").format("a")
        with pytest.raises(TypeError):
            Group.from_string("foo:enum=a|b").format(3)
        with pytest.raises(TypeError):
            Group.from_string("foo:fmt=02d").format(dt.datetime.now())

        with pytest.raises(ValueError):
            Group.from_string("foo:fmt=02d").format("a")

    @given(ref=StGroup.group_values(min_n_value=1, max_n_value=10))
    def test_format_parse_roundtrip_hp(self, ref: GroupValues) -> None:
        grp = Group.from_string(ref.definition)
        for value in ref.values:
            formatted = grp.add_presuffix(grp.format(value))
            print(repr(value), repr(formatted))
            assert grp.parse(formatted) == value


class TestGroupSelection:
    @pytest.fixture
    def groups(self) -> GroupList:
        groups = GroupList()
        groups.groups = [
            Group.from_string("foo:fmt=d"),
            Group.from_string("bar:fmt=d"),
            Group.from_string("foo:fmt=s"),
            Group.from_string("Y"),
            Group.from_string("m"),
            Group.from_string("Y:date=start"),
            Group.from_string("m:date=start"),
        ]
        return groups

    def test_by_index(self, groups: GroupList) -> None:
        assert groups.get_groups_indices(0) == [0]
        assert groups.get_groups_indices(4) == [4]

    def test_index_out_of_range(self, groups: GroupList) -> None:
        with pytest.raises(IndexError):
            groups.get_groups_indices(7)
        with pytest.raises(IndexError):
            groups.get_groups_indices(-1)

    def test_by_name(self, groups: GroupList) -> None:
        # groups can share the same name: all indices are returned, sorted
        assert groups.get_groups_indices("foo") == [0, 2]
        assert groups.get_groups_indices("bar") == [1]
        assert groups.get_groups_indices("Y") == [3]
        assert groups.get_groups_indices("start__Y") == [5]

    def test_by_date_name(self, groups: GroupList) -> None:
        assert groups.get_groups_indices("date") == [3, 4]
        assert groups.get_groups_indices("start") == [5, 6]

    def test_unknown_name(self, groups: GroupList) -> None:
        with pytest.raises(IndexError):
            groups.get_groups_indices("nope")
        # a registered element with no group in the list
        with pytest.raises(IndexError):
            groups.get_groups_indices("d")

    def test_bad_key_type(self, groups: GroupList) -> None:
        with pytest.raises(TypeError):
            groups.get_groups_indices(1.5)  # pyrefly: ignore[bad-argument-type]

    def test_get_date_names(self, groups: GroupList) -> None:
        assert groups.get_date_names() == {"date", "start"}

        groups.groups = [Group.from_string("foo:fmt=d")]
        assert groups.get_date_names() == set()
