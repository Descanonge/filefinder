"""Test main features."""

from __future__ import annotations

import calendar
import datetime as dt
import logging
import os
import re
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar, Literal

import pytest
from _pytest.logging import LogCaptureFixture
from lib import EXAMPLE_DATE, EXAMPLE_DATE_VALUES, assert_fixed, assert_unfixed
from lib.tmp_dir import TmpDirectory, TmpDirectoryExample

from filefinder import Finder, find, make_filename
from filefinder.date_elements import DATE_ELEMENTS
from filefinder.finder import _log_list
from filefinder.group import Group
from filefinder.matches import FileMatch, ParseStatus

log = logging.getLogger(__name__)


@dataclass
class PatternExample:
    pattern: str
    names: list[str]


pattern_general = PatternExample(
    pattern=os.sep.join(  # noqa: PTH118
        [
            "A_%(fmt_int:fmt=02d)_%(fmt_str:fmt=s)_%(custom_rgx:rgx=.*)",
            "%(bool:bool=true.:false.)%(enum:enum=a|b+|c)%(optional:fmt=.1f:pre=&:opt).txt",
        ]
    ),
    names=["fmt_int", "fmt_str", "custom_rgx", "bool", "enum", "optional"],
)
pattern_double = PatternExample(
    pattern="A-%(fmt_int:fmt=02d)_B-%(fmt_int:fmt=02d)_C-%(other:bool=a:b).txt",
    names=["fmt_int", "fmt_int", "other"],
)
pattern_dates = PatternExample(
    pattern=os.sep.join(  # noqa: PTH118
        [
            "%(Y)",
            (
                "%(Y)%(m)%(d)-%(j)_"
                "%(Y:date=date2)%(m:date=date2)%(d:date=date2)-%(j:date=date2).txt"
            ),
        ]
    ),
    names=["Y", "Y", "m", "d", "j", "date2__Y", "date2__m", "date2__d", "date2__j"],
)
pattern_datetime = PatternExample(
    pattern="%(F)_%(H)%(M)%(S)_%(x:date=date2)_%(T:date=date2).txt",
    names=["F", "H", "M", "S", "date2__x", "date2__T"],
)

pattern_examples = [pattern_general, pattern_double, pattern_dates, pattern_datetime]


class TestCreation:
    @pytest.mark.parametrize("pattern", pattern_examples)
    def test_group_names(self, pattern: PatternExample) -> None:
        """Test that we retain group names, and the correct number of groups."""
        f = Finder(pattern.pattern)
        assert f.n_groups == len(pattern.names)
        assert f.get_group_names() == set(pattern.names)
        for grp, name in zip(f.groups, pattern.names, strict=True):
            assert grp.name == name

    @pytest.mark.parametrize("pattern", pattern_examples)
    def test_group_names_fixed(self, pattern: PatternExample) -> None:
        """Test that get_group_names can select only fixed groups."""
        f = Finder(pattern.pattern)
        fixed = set()
        for name in pattern.names[::2]:
            f.fix({name: "a"}, regex=True)
            fixed.add(name)
        assert f.get_group_names(fixed=True) == fixed

    def test_get_date_names(self) -> None:
        finder = Finder(pattern_general.pattern)
        assert finder.get_date_names() == set()

        finder = Finder(pattern_dates.pattern)
        assert finder.get_date_names() == {"date", "date2"}

        finder = Finder(pattern_datetime.pattern)
        assert finder.get_date_names() == {"date", "date2"}

        finder = Finder("%(Y:date=start)%(j:date=start)_%(Y:date=end)%(j:date=end)")
        assert finder.get_date_names() == {"start", "end"}

    def test_get_groups(self) -> None:
        """Test that Finder.get_groups return the correct groups given a group name."""

        def assert_indices(f: Finder, key: str, indices: list[int]) -> None:
            assert f.get_groups_indices(key) == indices

        f = Finder(pattern_general.pattern)
        for i, name in enumerate(pattern_general.names):
            assert_indices(f, name, [i])

        f = Finder(pattern_double.pattern)
        assert_indices(f, "fmt_int", [0, 1])
        assert_indices(f, "other", [2])

        f = Finder(pattern_dates.pattern)
        assert_indices(f, "date", [0, 1, 2, 3, 4])
        assert_indices(f, "date2", [5, 6, 7, 8])

    def test_find_groups(self) -> None:
        """Groups are found at the right place."""
        finder = Finder(pattern_general.pattern)
        assert finder._find_groups(pattern_general.pattern) == [
            ("fmt_int:fmt=02d", 2, 19),
            ("fmt_str:fmt=s", 21, 36),
            ("custom_rgx:rgx=.*", 38, 57),
            ("bool:bool=true.:false.", 59, 83),
            ("enum:enum=a|b+|c", 84, 102),
            ("optional:fmt=.1f:pre=&:opt", 103, 131),
        ]

    def test_find_groups_no_end_delimiter(self) -> None:
        finder = Finder("")
        with pytest.raises(ValueError):
            finder._find_groups("A%(group_without_end]")

    def test_find_groups_no_spaces(self) -> None:
        # no space between groups
        pattern = "%(Y:date=start)%(m:date=start)"
        finder = Finder(pattern)
        assert finder._find_groups(pattern) == [
            ("Y:date=start", 0, 14),
            ("m:date=start", 15, 29),
        ]

    @pytest.mark.parametrize(
        "definition",
        [
            "normal_definition:fmt=d",
            "paren(in_name):fmt=0d",
            "paren_in_bool:bool=(opt1):opt2",
            "paren_in_rgx:rgx=(?:barr)",
        ],
    )
    def test_find_groups_def_contains_delimiter(self, definition: str) -> None:
        pattern = f"abc_%({definition})_def"
        start_idx = 4
        end_idx = len(pattern) - 5
        finder = Finder(pattern)
        assert finder._find_groups(pattern) == [(definition, start_idx, end_idx)]

    @pytest.mark.parametrize(
        "pattern",
        ["0_%(unbalanced(:fmt=d)", "0_%(unbalanced:rgx=(())", "0_%(unbalanced:bool=()"],
    )
    def test_find_groups_unbalanced_parentheses(self, pattern: str) -> None:
        with pytest.raises(ValueError):
            Finder(pattern)

    def test_find_groups_other_delimiters(self) -> None:
        pattern = "A_{{b:rgx=(some_regex.*)}}_{{c:fmt=02d}}"
        finder = Finder(pattern, group_delimiters=("", "{{", "}}"))
        assert finder._find_groups(pattern) == [
            ("b:rgx=(some_regex.*)", 2, 25),
            ("c:fmt=02d", 27, 39),
        ]

        # long prefix
        pattern = "A_abc(a:fmt=02d)_abcB"
        finder = Finder(pattern, group_delimiters=("abc", "(", ")"))
        assert finder._find_groups(pattern) == [("a:fmt=02d", 2, 15)]

        assert finder.get_group_names() == {"a"}

    def test_not_matching_group(self) -> None:
        # legal: non-capturing group
        f = Finder("0_%(paren_in_rgx:rgx=(?:barr))")
        assert f.find_matches("0_barr") is not None

        # illegal: additional capturing group
        f = Finder("0_%(paren_in_rgx:rgx=(barr))")
        with pytest.raises(IndexError):
            f.find_matches("0_barr")

    @pytest.mark.parametrize("pattern", pattern_examples)
    def test_file_type_from_pattern(self, pattern: PatternExample) -> None:
        finder = Finder(pattern.pattern)
        assert set(finder.file_type) == {"f", "d"}

        finder = Finder(pattern.pattern + os.sep)
        assert finder.file_type == "d"

    @pytest.mark.parametrize("pattern", pattern_examples)
    def test_finder_repr(self, pattern: PatternExample) -> None:
        f = Finder(pattern.pattern, root="data")
        lines = repr(f).splitlines()
        assert lines[0] == "Finder"
        assert lines[1] == "    root: data"
        assert lines[2] == f"    pattern: {pattern.pattern}"
        assert lines[-1] == "    not scanned"

    def test_finder_str(self) -> None:
        finder = Finder("A_%(Y)_%(enum:enum=a|b|c).nc", root=Path("root", "dir"))
        expected = Path("root", "dir", r" A_(\d{4})_(a|b|c)\.nc")
        assert str(finder) == f"Finder: {expected}"

    def test_regex(self) -> None:
        """Test that the correct regex is generated."""
        f = Finder(pattern_general.pattern)
        assert f.get_regex() == re.escape(os.sep).join(
            [
                r"A_(-?0*\d+)_(.*?)_(.*)",
                r"(true\.|false\.)(a|b\+|c)(\&(?:-?\d+\.\d{1}))?\.txt",
            ]
        )

        f = Finder(pattern_dates.pattern)
        rgx = r"(\d{4})(\d\d)(\d\d)\-(\d{3})"
        assert f.get_regex() == rf"(\d{{4}}){re.escape(os.sep)}{rgx}_{rgx}\.txt"

    def test_regex_subdirs(self) -> None:
        """Test regex is correctly split in subdirs."""
        f = Finder(pattern_general.pattern)
        assert f.get_regex_subdirs() == [
            r"A_(-?0*\d+)_(.*?)_(.*)",
            r"(true\.|false\.)(a|b\+|c)(\&(?:-?\d+\.\d{1}))?\.txt",
        ]

        f = Finder(pattern_dates.pattern)
        rgx = r"(\d{4})(\d\d)(\d\d)\-(\d{3})"
        assert f.get_regex_subdirs() == [r"(\d{4})", rf"{rgx}_{rgx}\.txt"]

    def test_regex_outside_groups(self) -> None:
        """Test regex is correct when allow regex outside groups."""
        pattern = re.escape(os.sep).join(
            [
                "A_.*",
                "B_[012]_%(fmt_int:fmt=02d)_%(fmt_str:fmt=s)_%(custom_rgx:rgx=.*)",
                r"%(bool:bool=true.:false.)%(optional:fmt=.1f:pre=&:opt)\.txt",
            ]
        )
        finder = Finder(pattern, regex_outside_groups=True)
        assert finder.get_regex_subdirs() == [
            r"A_.*",
            r"B_[012]_(-?0*\d+)_(.*?)_(.*)",
            r"(true\.|false\.)(\&(?:-?\d+\.\d{1}))?\.txt",
        ]

        filename = Path("A_anything", "B_1_05_sfmt_anything", "true..txt")
        filematch = finder.find_matches(filename)
        assert filematch is not None


class AssertClear:
    def __init__(self, finder: Finder, clear: bool = True) -> None:
        self.finder = finder
        self.clear = clear

    def __enter__(self) -> None:
        filematch = self.finder.find_matches(Path("A_01_a_b", "true.b+&0.5.txt"))
        assert filematch is not None
        self.finder._matches = [filematch]
        self.finder.scanned = True

    def __exit__(self, exc_type, exc_val, exc_tb) -> Literal[False]:  # noqa: ANN001
        if self.clear:
            assert len(self.finder._matches) == 0
            assert not self.finder.scanned
        else:
            assert len(self.finder._matches) > 0
            assert self.finder.scanned

        if exc_val is not None:
            raise exc_val
        return False


class TestClearCache:
    def get_finder(self) -> Finder:
        return Finder(pattern_general.pattern)

    def assert_cleared(self, finder: Finder, **kwargs: bool) -> AssertClear:
        return AssertClear(finder, **kwargs)

    def test_nothing(self) -> None:
        finder = self.get_finder()
        with self.assert_cleared(finder, clear=False):
            pass

        with pytest.raises(AssertionError), self.assert_cleared(finder):
            pass

    def test_set_properties(self) -> None:
        finder = self.get_finder()

        # No changes
        with self.assert_cleared(finder, clear=False):
            finder.scan_everything = False
        with self.assert_cleared(finder, clear=False):
            finder.regex_outside_groups = False
        with self.assert_cleared(finder, clear=False):
            finder.follow_symlinks = False
        with self.assert_cleared(finder, clear=False):
            finder.file_type = "fd"

        # Changes
        with self.assert_cleared(finder):
            finder.scan_everything = True
        with self.assert_cleared(finder):
            finder.regex_outside_groups = True
        finder.regex_outside_groups = False
        with self.assert_cleared(finder):
            finder.follow_symlinks = True
        with self.assert_cleared(finder):
            finder.file_type = "f"

    def test_set_group_delim_properties(self) -> None:
        finder = self.get_finder()
        finder.fix(fmt_int=1)
        finder.add_group_filter("fmt_int", bool)

        # No changes
        with self.assert_cleared(finder, clear=False):
            finder.group_delimiters = ("%", "(", ")")
        assert finder.groups[0].fixed

        # Changes
        with self.assert_cleared(finder):
            finder.group_delimiters = ("", "{{", "}}")
        assert len(finder.groups) == 0
        assert len(finder.filters) == 0

    def test_set_group_delim_bad(self) -> None:
        finder = self.get_finder()

        with pytest.raises(IndexError):
            finder.group_delimiters = ("[", "]")  # type: ignore[bad-argument]

    def test_set_pattern_properties(self) -> None:
        finder = self.get_finder()
        finder.fix(fmt_int=1)
        finder.add_group_filter("fmt_int", bool)

        # No changes
        with self.assert_cleared(finder, clear=False):
            finder.pattern = finder.pattern
        assert finder.groups[0].fixed

        # Changes
        with self.assert_cleared(finder):
            finder.pattern = pattern_double.pattern
        assert not finder.groups[0].fixed
        assert len(finder.filters) == 0

    def test_fix(self) -> None:
        finder = self.get_finder()
        with self.assert_cleared(finder):
            finder.fix(fmt_int=1)

    def test_unfix(self) -> None:
        finder = self.get_finder()

        finder.fix(fmt_int=1, fmt_str="a")
        with self.assert_cleared(finder):
            finder.unfix("fmt_int")

        finder.fix(fmt_int=1)
        with self.assert_cleared(finder):
            finder.unfix()

    def test_filter(self) -> None:
        finder = self.get_finder()

        with self.assert_cleared(finder, clear=False):
            finder.add_filter(lambda *_: True)
        with self.assert_cleared(finder, clear=False):
            finder.add_group_filter("fmt_int", lambda _: True)

        with self.assert_cleared(finder):
            finder.remove_group_filters("fmt_int")
        with self.assert_cleared(finder):
            finder.clear_filters()


class TestFixing:
    @staticmethod
    def assert_fixed_names(finder: Finder, names: set[str]) -> None:
        """Assert that exactly the groups with these names are fixed."""
        assert {g.name for g in finder.groups if g.fixed} == names
        for group in finder.groups:
            if group.name in names:
                assert group.fixed
            else:
                assert_unfixed(group)

    def test_fix_consecutive(self) -> None:
        finder = Finder(pattern_general.pattern)
        groups = {g.name: g for g in finder.groups}

        # Fix a single group
        finder.fix(fmt_int=2)
        assert_fixed(groups["fmt_int"], 2, "value")
        self.assert_fixed_names(finder, {"fmt_int"})

        # Fix another single group
        finder.fix(optional=0.5)
        assert_fixed(groups["optional"], 0.5, "value")
        self.assert_fixed_names(finder, {"fmt_int", "optional"})

        # Fix two groups
        finder.fix(fmt_str="a.", bool=True)
        assert_fixed(groups["fmt_str"], "a.", "value")
        assert_fixed(groups["bool"], True, "value")
        self.assert_fixed_names(finder, {"fmt_int", "optional", "fmt_str", "bool"})

        # Unfix one group
        finder.unfix("bool")
        self.assert_fixed_names(finder, {"fmt_int", "optional", "fmt_str"})

        # Unfix two groups
        finder.unfix("fmt_int", "fmt_str")
        self.assert_fixed_names(finder, {"optional"})

        # Unfix everything
        finder.unfix()
        self.assert_fixed_names(finder, set())

    def test_fix_double(self) -> None:
        """Test correct fix when multiple groups have the same name."""
        finder = Finder(pattern_double.pattern)

        finder.fix(fmt_int=1)
        assert_fixed(finder.groups[0], 1)
        assert_fixed(finder.groups[1], 1)

        # Fix by index
        finder.fix({0: 2})
        assert_fixed(finder.groups[0], 2)
        assert_fixed(finder.groups[1], 1)

        # Unfix by index
        finder.unfix(1)
        assert_fixed(finder.groups[0], 2)
        assert_unfixed(finder.groups[1])

        # Fix regex
        finder.unfix()
        finder.fix(fmt_int=".custom.", regex=True)
        assert_fixed(finder.groups[0], ".custom.", "regex")
        assert_fixed(finder.groups[1], ".custom.", "regex")

    def test_fix_list(self) -> None:
        """Test fixing list of values."""
        finder = Finder(pattern_general.pattern)
        groups = {grp.name: grp for grp in finder.groups}

        # Format int
        finder.fix(fmt_int=[0, 1, 2])
        assert_fixed(groups["fmt_int"], [0, 1, 2], "list_value")

        # Format float with prefix
        finder.fix(optional=[0.0, 0.5, 1.0])
        assert_fixed(groups["optional"], [0.0, 0.5, 1.0], "list_value")

        # Fix two groups
        finder.fix(fmt_str=["a.", "b."], bool=[True, False])
        assert_fixed(groups["fmt_str"], ["a.", "b."], "list_value")
        assert_fixed(groups["bool"], [True, False], "list_value")

    def assert_fixed_multiple(
        self, groups: Sequence[Group], values: Sequence[Any | None]
    ) -> None:
        values_map = {i: v for i, v in enumerate(values) if v is not None}
        for i, group in enumerate(groups):
            if i in values_map:
                assert_fixed(group, values_map[i], "value")
            else:
                assert_unfixed(group)

    def test_fix_date(self) -> None:
        finder = Finder(pattern_dates.pattern)
        finder.fix(date=dt.datetime(2086, 3, 2))
        self.assert_fixed_multiple(finder.groups, [2086, 2086, 3, 2, 61])

    def test_fix_date__two_dates(self) -> None:
        finder = Finder(pattern_dates.pattern)
        finder.fix(date=dt.datetime(2086, 3, 2), date2=dt.date(2087, 4, 3))
        self.assert_fixed_multiple(
            finder.groups, [2086, 2086, 3, 2, 61, 2087, 4, 3, 93]
        )

    def test_fix_date__datetime(self) -> None:
        finder = Finder(pattern_datetime.pattern)
        finder.fix(
            date=dt.datetime(2086, 3, 2, 15, 16, 17),
            date2=dt.datetime(2087, 4, 3, 18, 19, 20),
        )
        self.assert_fixed_multiple(
            finder.groups, ["2086-03-02", 15, 16, 17, "20870403", "181920"]
        )

    def test_fix_date_list(self) -> None:
        """A date pseudo-group can be fixed with a list of dates."""
        finder = Finder("%(Y)-%(m)-%(d).txt")
        finder.fix(date=[dt.datetime(2000, 1, 10), dt.datetime(2000, 2, 15)])
        assert_fixed(finder.groups[0], [2000, 2000], "list_value")
        assert_fixed(finder.groups[1], [1, 2], "list_value")
        assert_fixed(finder.groups[2], [10, 15], "list_value")
        assert finder.get_regex() == r"(2000|2000)\-(01|02)\-(10|15)\.txt"

    def test_fix_date_wrong(self) -> None:
        finder = Finder("%(Y).ext")
        with pytest.raises(TypeError):
            finder.fix(date=1)
        with pytest.raises(TypeError):
            finder.fix(date="2010/05/12")
        with pytest.raises(TypeError):
            finder.fix(date=[dt.datetime(2012, 6, 1), 1])

    def test_fix_date_all(self) -> None:
        """Test fixing all date elements at once."""
        finder = Finder("_".join(f"%({elt})" for elt in DATE_ELEMENTS))
        groups = {grp.name: grp for grp in finder.groups}

        finder.fix(date=EXAMPLE_DATE)

        for elt, (value, _) in EXAMPLE_DATE_VALUES.items():
            assert_fixed(groups[elt], value, "value")

    def test_fix_value_in_regex(self) -> None:
        """A fixed value replaces the group regex (formatted and escaped)."""
        finder = Finder("A_%(fmt_int:fmt=02d).txt")
        finder.fix(fmt_int=2)
        assert_fixed(finder.groups[0], 2, "value")
        assert finder.get_regex() == r"A_(02)\.txt"

    def test_fix_regex(self) -> None:
        """Fix with regex=True uses strings as-is; lists are joined with OR."""
        finder = Finder("A_%(fmt_int:fmt=02d).txt")
        finder.fix(fmt_int=r"\d+", regex=True)
        assert_fixed(finder.groups[0], r"\d+", "regex")
        assert finder.get_regex() == r"A_(\d+)\.txt"

        finder.fix(fmt_int=[r"\d+", "a+"], regex=True)
        assert_fixed(finder.groups[0], [r"\d+", "a+"], "list_regex")
        assert finder.get_regex() == r"A_(\d+|a+)\.txt"

    def test_fix_optional_none_in_regex(self) -> None:
        """Fixed None gives an empty match; a list containing None stays optional."""
        finder = Finder(r"A%(opt:fmt=.1f:pre=&:opt).txt")
        finder.fix(opt=None)
        assert_fixed(finder.groups[0], None, "value")
        assert finder.get_regex() == r"A()\.txt"

        finder.fix(opt=[None, 0.5])
        assert_fixed(finder.groups[0], [None, 0.5], "list_value")
        assert finder.get_regex() == r"A(\&(?:0\.5))?\.txt"

    def test_fix_dict_and_kwargs_precedence(self) -> None:
        """Keyword fixes take precedence over the positional dict."""
        finder = Finder("A_%(fmt_int:fmt=02d).txt")
        finder.fix({"fmt_int": 1}, fmt_int=2)
        assert_fixed(finder.groups[0], 2, "value")

    def test_fix_bad_key(self) -> None:
        """Unknown names and bad key types raise."""
        finder = Finder("A_%(fmt_int:fmt=02d).txt")
        with pytest.raises(IndexError):
            finder.fix(nope=1)
        with pytest.raises(TypeError):
            finder.fix({1.5: 1})

    def test_find_matches_with_fix(self) -> None:
        """find_matches only matches files respecting the fixes."""
        finder = Finder("A_%(fmt_int:fmt=02d).txt")
        finder.fix(fmt_int=5)
        assert finder.find_matches("A_05.txt") is not None
        assert finder.find_matches("A_06.txt") is None


class TestMatches:
    DEFAULT_FILENAME = Path("A_05_abc_def", "true.b+&-15.2.txt")
    DEFAULT_MATCH: ClassVar = {
        "fmt_int": ("05", 5),
        "fmt_str": ("abc", "abc"),
        "custom_rgx": ("def", "def"),
        "bool": ("true.", True),
        "enum": ("b+", "b+"),
        "optional": ("&-15.2", -15.2),
    }

    def get_filematch(
        self, filename: str | Path | None = None
    ) -> tuple[Finder, FileMatch]:
        if filename is None:
            filename = self.DEFAULT_FILENAME

        finder = Finder(pattern_general.pattern)
        filematch = finder.find_matches(filename)

        assert filematch is not None
        assert len(filematch) == len(finder.groups)

        return finder, filematch

    def test_filematch_simple(self) -> None:
        _, filematch = self.get_filematch()
        assert filematch is not None

    def test_filematch_absolute(self) -> None:
        filename = Path("root", "dir", "A_05_abc_def", "true.b+&-15.2.txt")
        finder = Finder(pattern_general.pattern, root=Path("root", "dir"))

        assert finder.find_matches(filename) is None
        assert finder.find_matches(filename, relative=False) is not None

    def test_unparsed(self) -> None:
        """Test accessing unparsed matches."""
        _, filematch = self.get_filematch()

        for name, (expected, _) in self.DEFAULT_MATCH.items():
            assert filematch.get_value(name, parse=False) == expected

        # Make sure we have not triggered any parsing
        for group_match in filematch.matches:
            assert group_match._parsed is ParseStatus.NOT_PARSED

    def test_parse(self) -> None:
        """Test parsing values."""
        _, filematch = self.get_filematch()

        for name, (_, expected) in self.DEFAULT_MATCH.items():
            assert filematch.get_value(name) == expected
            assert filematch[name] == expected

        # Make sure the parsed value is cached
        for group_match in filematch.matches:
            assert group_match._parsed is not ParseStatus.NOT_PARSED

    def test_lazy_parsed(self) -> None:
        _, filematch = self.get_filematch()

        assert filematch.matches[0].match_lazy_parsed == "05"
        assert filematch.matches[1].match_lazy_parsed == "abc"
        assert filematch.matches[3].match_lazy_parsed == "true."

        # trigger parsing for one group
        filematch.matches[3].get_match()
        assert filematch.matches[0].match_lazy_parsed == "05"
        assert filematch.matches[1].match_lazy_parsed == "abc"
        assert filematch.matches[3].match_lazy_parsed is True  # type: ignore[unnecessary-comparison]

    def test_optional(self) -> None:
        """Test optional group has empty match."""
        _, filematch = self.get_filematch(Path("A_05_abc_def", "true.b+.txt"))
        assert filematch is not None

        assert filematch.get_value("optional", parse=False) == ""
        assert filematch["optional"] is None

    def test_bad_parse(self) -> None:
        """Test status value is set, and raises when necessary."""
        finder = Finder("%(a:fmt=d:rgx=.*)")
        filematch = finder.find_matches("bad")
        assert filematch is not None

        assert filematch.get_value("a", parse=False) == "bad"
        with pytest.raises(ValueError):
            assert filematch.get_value("a")

        assert filematch.matches[0]._parsed is ParseStatus.FAILED
        assert filematch.matches[0].get_match(raise_on_unparsed=False) == "bad"

    def test_multiple_values(self) -> None:
        """Test parsing with multiple groups of the same name."""
        finder = Finder(pattern_double.pattern)
        filematch = finder.find_matches("A-01_B-01_C-a.txt")
        assert filematch is not None
        assert filematch.get_values("fmt_int") == [1, 1]
        assert filematch["fmt_int"] == 1

        filematch = finder.find_matches("A-01_B-02_C-a.txt")
        assert filematch is not None
        assert filematch.get_values("fmt_int") == [1, 2]
        # first value is selected
        with pytest.warns(UserWarning):
            assert filematch["fmt_int"] == 1

    def test_date(self) -> None:
        """Test retrieving dates."""
        finder = Finder(pattern_dates.pattern)
        filematch = finder.find_matches(Path("2086", "20860302-061_20870403-093.txt"))
        assert filematch is not None

        assert filematch["Y"] == 2086
        assert filematch["m"] == 3
        assert filematch["date2__Y"] == 2087
        assert filematch["date2__j"] == 93

        assert filematch["date"] == dt.datetime(2086, 3, 2)
        assert filematch["date2"] == dt.datetime(2087, 4, 3)

    def test_all_date_formats(self) -> None:
        finder = Finder("_".join(f"%({elt})" for elt in EXAMPLE_DATE_VALUES))
        filename = "_".join(s for _, s in EXAMPLE_DATE_VALUES.values())
        filematch = finder.find_matches(filename)
        assert filematch is not None
        for elt, (value, _) in EXAMPLE_DATE_VALUES.items():
            assert filematch[elt] == value
        assert filematch["date"] == EXAMPLE_DATE

    def test_default_date(self) -> None:
        finder = Finder("%(m)_%(d)_%(M)")
        filematch = finder.find_matches(Path("04_28_17"))
        assert filematch is not None
        assert filematch["date"] == dt.datetime(1970, 4, 28, 0, 17)

        # Use same as default
        assert filematch.get_value(
            "date", default_date=dt.datetime(1970, 1, 1)
        ) == dt.datetime(1970, 4, 28, 0, 17)
        assert filematch.get_value("date", default_date={}) == dt.datetime(
            1970, 4, 28, 0, 17
        )

        # Change default time
        assert filematch.get_value(
            "date", default_date=dt.datetime(1970, 1, 1, 8, 35, 55)
        ) == dt.datetime(1970, 4, 28, 8, 17, 55)
        assert filematch.get_value(
            "date",
            default_date={"H": 8, "M": 35, "S": 55},
        ) == dt.datetime(1970, 4, 28, 8, 17, 55)

        # Change default date
        assert filematch.get_value(
            "date", default_date=dt.datetime(2012, 5, 6)
        ) == dt.datetime(2012, 4, 28, 0, 17)
        assert filematch.get_value(
            "date", default_date={"Y": 2012, "m": 5, "d": 6}
        ) == dt.datetime(2012, 4, 28, 0, 17)

    def test_month(self) -> None:
        finder = Finder("%(Y)_%(B)")

        name = calendar.month_name[2]
        names = [
            name,
            name.lower(),
            name.upper(),
        ]
        for name in names:
            filematch = finder.find_matches(Path(f"2012_{name}"))
            assert filematch is not None
            assert filematch["B"] == name
            assert filematch["date"] == dt.datetime(2012, 2, 1)

    def test_datetime(self) -> None:
        finder = Finder(pattern_datetime.pattern)
        filematch = finder.find_matches(Path("2086-03-02_151617_20870403_181920.txt"))
        assert filematch is not None

        assert filematch["F"] == "2086-03-02"
        assert filematch["H"] == 15
        assert filematch["M"] == 16
        assert filematch["S"] == 17

        assert filematch["date2__x"] == "20870403"
        assert filematch["date2__T"] == "181920"

        assert filematch["date"] == dt.datetime(2086, 3, 2, 15, 16, 17)
        assert filematch["date2"] == dt.datetime(2087, 4, 3, 18, 19, 20)

    @pytest.mark.parametrize("pattern", pattern_examples)
    def test_wrong_filename(self, pattern: PatternExample) -> None:
        """Test obviously wrong filenames that won't match."""
        f = Finder(pattern.pattern)
        assert f.find_matches("this is very wrong") is None
        assert f.find_matches("") is None

    def test_match_group_repr(self) -> None:
        _, filematch = self.get_filematch()
        assert repr(filematch.matches[0]) == "FormatGroup[fmt_int:02d] = '05'"
        assert repr(filematch.matches[3]) == "BoolGroup[bool:true.|false.] = 'true.'"
        assert repr(filematch.matches[4]) == "EnumGroup[enum:a|b+|c] = 'b+'"

        # trigger parsing
        filematch.matches[0].get_match()
        assert repr(filematch.matches[0]) == "FormatGroup[fmt_int:02d] = 5"
        assert repr(filematch.matches[3]) == "BoolGroup[bool:true.|false.] = 'true.'"
        assert repr(filematch.matches[4]) == "EnumGroup[enum:a|b+|c] = 'b+'"

    def test_filematch_str(self) -> None:
        _, filematch = self.get_filematch()
        assert str(filematch) == f"FileMatch[{self.DEFAULT_FILENAME}]"

    def test_filematch_repr(self) -> None:
        finder = Finder(f"A{os.sep}%(Y)_%(enum:enum=a|b|c)_%(bool:bool=a:b).txt")
        filename = f"A{os.sep}2026_a_b.txt"
        filematch = finder.find_matches(filename)
        assert filematch is not None

        g0 = "DateGroup[Y:04d] = '2026'"
        g1 = "EnumGroup[enum:a|b|c] = 'a'"
        g2 = "BoolGroup[bool:a|b] = 'b'"
        assert repr(filematch) == "\n".join(
            [
                f"FileMatch[{filename}]",
                f"    {{{g0}, {g1}, {g2}}}",
            ]
        )

    def test_iter(self) -> None:
        finder = Finder(f"A{os.sep}%(Y)_%(enum:enum=a|b|c)_%(bool:bool=a:b).txt")
        filename = f"A{os.sep}2026_a_b.txt"
        filematch = finder.find_matches(filename)
        assert filematch is not None

        g0 = "DateGroup[Y:04d] = '2026'"
        g1 = "EnumGroup[enum:a|b|c] = 'a'"
        g2 = "BoolGroup[bool:a|b] = 'b'"
        for group_match, ref in zip(filematch, [g0, g1, g2], strict=True):
            assert str(group_match) == ref


class TestMakeFilename:
    def test_by_value(self) -> None:
        finder = Finder(pattern_general.pattern, root="base")

        fixes: dict[str, Any] = {
            "fmt_int": 1,
            "fmt_str": "a+",
            "custom_rgx": "b+",
            "bool": True,
            "enum": "b+",
            "optional": 0.1,
        }
        filename = Path("base", "A_01_a+_b+", "true.b+&0.1.txt")

        assert finder.make_filename(fixes) == filename  # pyrefly: ignore[bad-argument-type] (mapping is invariant in key)
        assert finder.make_filename(**fixes) == filename

        finder.fix(fixes)
        assert finder.make_filename() == filename

    def test_relative(self) -> None:
        root = Path("base")
        filename = Path("A_01_a+_b+", "true.b+&0.1.txt")

        finder = Finder(pattern_general.pattern, root=root)
        fixes: dict[str, Any] = {
            "fmt_int": 1,
            "fmt_str": "a+",
            "custom_rgx": "b+",
            "bool": True,
            "enum": "b+",
            "optional": 0.1,
        }

        assert finder.make_filename(**fixes) == root / filename
        assert finder.make_filename(relative=True, **fixes) == filename

    def test_wrong(self) -> None:
        finder = Finder(pattern_general.pattern, root="base")

        with pytest.raises(KeyError):
            finder.make_filename()
        with pytest.raises(KeyError):
            finder.make_filename(fmt_int=1, bool=True)

        finder = Finder("", regex_outside_groups=True, root="")
        with pytest.raises(ValueError):
            finder.make_filename()

    def test_fixed(self) -> None:
        """Test that only some values can be fixed, and correct overwrite."""
        finder = Finder(pattern_general.pattern, root="base")

        finder.fix(
            fmt_int=1,
            fmt_str="a+",
            bool=True,
            enum="c",
        )
        assert finder.make_filename(custom_rgx="b+", optional=0.5) == Path(
            "base", "A_01_a+_b+", "true.c&0.5.txt"
        )

        assert finder.make_filename(custom_rgx="b+", optional=0.5, fmt_int=5) == Path(
            "base", "A_05_a+_b+", "true.c&0.5.txt"
        )

    def test_optional(self) -> None:
        """Optional groups do not have to be fixed."""
        finder = Finder(pattern_general.pattern, root="base")

        finder.fix(
            fmt_int=1,
            fmt_str="a+",
            bool=True,
            enum="a",
        )
        assert finder.make_filename(
            fmt_int=1, fmt_str="a", custom_rgx="b", bool=False
        ) == Path("base", "A_01_a_b", "false.a.txt")

    def test_fixed_none_optional(self) -> None:
        """A group fixed to None does not appear in the generated filename."""
        finder = Finder(pattern_general.pattern, root="base")
        finder.fix(fmt_int=1, fmt_str="a+", custom_rgx="b+", bool=True, enum="a")
        expected = Path("base", "A_01_a+_b+", "true.a.txt")

        assert finder.make_filename() == expected
        assert finder.make_filename(optional=None) == expected

        finder.fix(optional=None)
        assert finder.make_filename() == expected

        # takes precedence over fixes
        finder.fix(optional=5)
        assert finder.make_filename(optional=None) == expected

    def test_multiple_fix(self) -> None:
        """The first value is used when fixed to multiple values."""
        finder = Finder(pattern_general.pattern, root="base")

        finder.fix(
            fmt_int=[1, 2, 3],
            fmt_str=["a1", "a2"],
            bool=[True, False],
            enum=["b+", "a"],
        )
        assert finder.make_filename(custom_rgx="b1", optional=0.5) == Path(
            "base", "A_01_a1_b1", "true.b+&0.5.txt"
        )

        assert finder.make_filename(custom_rgx="b1", optional=0.5, fmt_int=2) == Path(
            "base", "A_02_a1_b1", "true.b+&0.5.txt"
        )

    def test_fix_regex(self) -> None:
        finder = Finder(pattern_general.pattern, root="base")
        finder.fix(enum=".custom.", regex=True)
        fixes: dict[str, Any] = {
            "fmt_int": 1,
            "fmt_str": "a+",
            "custom_rgx": "b+",
            "bool": True,
            "optional": 0.1,
        }
        assert finder.make_filename(**fixes) == Path(
            "base", "A_01_a+_b+", "true..custom.&0.1.txt"
        )

    def test_precedence(self) -> None:
        finder = Finder(pattern_general.pattern, root="base")

        finder.fix(fmt_int=1, fmt_str="a1")
        finder.fix(custom_rgx=".rgx")
        fixes = {"fmt_int": 2, "fmt_str": "str+", "bool": True, "enum": "enum+"}
        fixes_str: dict[int | str, str] = {
            "fmt_int": "03",
            "bool": "bool+",
            "optional": "opt",
        }

        assert finder.make_filename(**fixes, fixes_str=fixes_str) == Path(
            "base", "A_03_str+_.rgx", "bool+enum+opt.txt"
        )

    def test_doubles(self) -> None:
        """Multiple groups with the same name are correctly handled."""
        finder = Finder(pattern_double.pattern, root="base")
        assert finder.make_filename(fmt_int=1, other=True) == Path(
            "base", "A-01_B-01_C-a.txt"
        )

        finder.fix(fmt_int=1)
        assert finder.make_filename({0: 2}, other=True) == Path(
            "base", "A-02_B-01_C-a.txt"
        )

    def test_dates(self) -> None:
        finder = Finder(pattern_dates.pattern, root="base")

        assert finder.make_filename(
            date=dt.datetime(2086, 3, 2), date2=dt.datetime(2087, 4, 3)
        ) == Path("base", "2086", "20860302-061_20870403-093.txt")

        finder.fix(date=dt.datetime(2086, 3, 2), date2=dt.datetime(2087, 4, 3))
        assert finder.make_filename({"date2__d": 4}, d=3) == Path(
            "base", "2086", "20860303-061_20870404-093.txt"
        )


class TestFileScan:
    def setup(self, tmp_path: Path) -> None:
        self.tmp_dir = TmpDirectoryExample(tmp_path)
        for i in range(20):
            self.tmp_dir.create_file(f"invalid_files_{i}.ext", save=False)
        self.finder = self.tmp_dir.get_filefinder()

    def assert_files(self, ref_files: Sequence[Path]) -> None:
        assert len(self.finder.matches) == len(ref_files)
        for f, f_ref in zip(
            self.finder.get_files(relative=True), ref_files, strict=False
        ):
            assert f == f_ref

    def test_setup(self, tmp_path: Path) -> None:
        tmp_dir = TmpDirectoryExample(
            tmp_path, dates=[dt.datetime(2086, 2, 3)], params=[0.0], options=[1, None]
        )
        finder = tmp_dir.get_filefinder()

        files = [
            Path("2086", "test_2086-02-03_0.0.txt"),
            Path("2086", "test_2086-02-03_0.0_01.txt"),
        ]
        assert tmp_dir.files == files
        assert finder.get_files(relative=True) == files

    def test_simple(self, tmp_path: Path) -> None:
        self.setup(tmp_path)
        self.assert_files(self.tmp_dir.files)

    def test_absolute(self, tmp_path: Path) -> None:
        self.setup(tmp_path)
        for f, f_ref in zip(
            self.finder.get_files(relative=False), self.tmp_dir.files, strict=False
        ):
            assert f == self.tmp_dir.base_dir / f_ref

    def test_files_property(self, tmp_path: Path) -> None:
        self.setup(tmp_path)
        assert not self.finder.scanned
        assert len(self.finder._matches) == 0

        files = self.finder.files
        assert self.finder.scanned
        assert len(files) == len(self.tmp_dir.files)
        for f, f_ref in zip(files, self.tmp_dir.files, strict=False):
            assert f == self.tmp_dir.base_dir / f_ref

    @pytest.mark.parametrize(
        "fixes,expected",
        [
            pytest.param({"param": 0.0}, {"params": [0.0]}, id="param"),
            pytest.param(
                {"param": [0.0, 1.5]}, {"params": [0.0, 1.5]}, id="param_list"
            ),
            pytest.param(
                {"param": [0.0, 1.5, 5.0]}, {"params": [0.0, 1.5]}, id="overshoot"
            ),
            pytest.param({"param": 5.0}, {"params": []}, id="empty"),
            pytest.param(
                {"Y": 2001},
                {
                    "dates": [
                        d for d in TmpDirectoryExample.DEFAULT_DATES if d.year == 2001
                    ]
                },
                id="year",
            ),
            pytest.param({"option": None}, {"options": [None]}, id="option_none"),
            pytest.param({"option": [1, 2]}, {"options": [1, 2]}, id="option_list"),
            pytest.param(
                {"option": [1, 2, None]},
                {"options": [None, 1, 2]},
                id="option_none_list",
            ),
            pytest.param(
                {"param": 1.5, "option": [1, 2]},
                {"params": [1.5], "options": [1, 2]},
                id="multiple",
            ),
        ],
    )
    def test_fix(
        self,
        tmp_path: Path,
        fixes: dict[str, Any],
        expected: dict[str, Any],
    ) -> None:
        self.setup(tmp_path)
        self.finder.fix(**fixes)
        self.assert_files(self.tmp_dir.make_filenames(**expected))

    def test_basic_filter(self, tmp_path: Path) -> None:
        """A basic filter receives the finder and the filematch."""
        self.setup(tmp_path)
        self.finder.add_filter(lambda _finder, match: match["param"] >= 0)
        self.assert_files(self.tmp_dir.make_filenames(params=[0.0, 1.5]))

    @pytest.mark.parametrize(
        "group_name,filt,expected",
        [
            pytest.param("param", lambda x: abs(x) > 0, [-1.5, 1.5], id="param"),
            pytest.param(
                "option", lambda x: x is not None and x > 0, [1, 2], id="option_gt0"
            ),
            pytest.param(
                "option",
                lambda x: x is None or x > 0,
                [None, 1, 2],
                id="option_none_or_gt0",
            ),
            pytest.param(
                "date",
                lambda d: d.month == 1,
                [d for d in TmpDirectoryExample.DEFAULT_DATES if d.month == 1],
                id="dates",
            ),
        ],
    )
    def test_group_filter(
        self, tmp_path: Path, group_name: str, filt: Callable, expected: list[Any]
    ) -> None:
        self.setup(tmp_path)
        self.finder.add_group_filter(group_name, filt)
        expected_map = {group_name + "s": expected}
        self.assert_files(self.tmp_dir.make_filenames(**expected_map))

    def test_two_filters(self, tmp_path: Path) -> None:
        self.setup(tmp_path)
        self.finder.add_group_filter("param", lambda x: abs(x) > 0)
        self.finder.add_group_filter("option", lambda x: x is None or x > 1)
        self.assert_files(
            self.tmp_dir.make_filenames(params=[-1.5, 1.5], options=[None, 2])
        )

    def test_fix_and_filter(self, tmp_path: Path) -> None:
        self.setup(tmp_path)
        self.finder.fix(param=[0, 1.5])
        self.finder.add_group_filter("param", lambda x: abs(x) > 0)
        self.assert_files(self.tmp_dir.make_filenames(params=[1.5]))

    def test_new_filter(self, tmp_path: Path) -> None:
        self.setup(tmp_path)
        self.assert_files(self.tmp_dir.make_filenames())

        assert self.finder.scanned
        self.finder.add_group_filter("param", lambda x: abs(x) > 0)
        assert self.finder.scanned

        # make sure that finder is not actually scanning
        for f in self.tmp_dir.files:
            (self.tmp_dir.base_dir / f).unlink()

        self.assert_files(self.tmp_dir.make_filenames(params=[-1.5, 1.5]))

    def test_remove_filters(self, tmp_path: Path) -> None:
        self.setup(tmp_path)
        self.finder.add_filter(lambda _, filematch: abs(filematch["param"]) > 0)
        self.finder.add_group_filter("option", lambda x: x is None or x > 1)
        self.finder.add_group_filter("date", lambda d: d.month == 1)

        params = [-1.5, 1.5]
        options = [None, 2]
        dates = [d for d in TmpDirectoryExample.DEFAULT_DATES if d.month == 1]

        self.assert_files(
            self.tmp_dir.make_filenames(params=params, options=options, dates=dates)
        )

        # Remove a single group filter
        self.finder.remove_group_filters("date")
        assert not self.finder.scanned
        self.assert_files(self.tmp_dir.make_filenames(params=params, options=options))

        # remove all group filters
        self.finder.remove_group_filters()
        assert not self.finder.scanned
        assert len(self.finder.filters) == 1
        self.assert_files(self.tmp_dir.make_filenames(params=params))

        # remove all filters
        self.finder.clear_filters()

        assert not self.finder.scanned
        self.assert_files(self.tmp_dir.make_filenames())

    def test_date_filter_pass_unparsed_illegal(self) -> None:
        finder = Finder("%(Y)%(m)%(d)")
        with pytest.raises(KeyError, match="Cannot use "):
            finder.add_group_filter(
                "date", lambda _: True, on_parse_failure="pass_unparsed"
            )

    def test_replace_cache(self, tmp_path: Path) -> None:
        """Check that find_files clears the cache."""
        tmp_dir = TmpDirectory(tmp_path)

        file1 = tmp_dir.create_file("A_01.txt")
        file2 = tmp_dir.create_file("A_02.txt")

        finder = Finder("A_%(idx:fmt=02d).txt", root=tmp_dir.base_dir)
        assert finder.files == [file1, file2]

        file3 = tmp_dir.create_file("A_03.txt")
        file2.unlink()

        assert finder.files == [file1, file2]
        finder.find_files()
        assert finder.files == [file1, file3]

    def test_opt_directory(self, tmp_path: Path) -> None:
        """Test having a directory separator in an optional group."""
        tmp_dir = TmpDirectory(tmp_path)

        files = [
            ("0.txt",),
            ("a", "1.txt"),
            ("a", "c", "3.txt"),
            ("b", "2.txt"),
            ("b", "d", "4.txt"),
        ]
        for f_ref in files:
            tmp_dir.create_file(Path(*f_ref))

        sep = re.escape(os.sep)
        self.finder = Finder(
            f"%(folder:rgx=[a-z]{sep}:opt)%(folder:rgx=[a-z]{sep}:opt)%(param:fmt=d).txt",
            root=tmp_dir.base_dir,
            scan_everything=True,
        )
        self.assert_files(tmp_dir.files)

    def test_regex_outside_groups(self, tmp_path: Path) -> None:
        self.setup(tmp_path)
        self.finder = Finder(
            re.escape(os.sep).join(
                [
                    r"\d{4}",
                    r"test_\d{4}-\d\d-\d\d_%(param:fmt=.1f)%(option:fmt=02d:pre=_:opt).txt",
                ]
            ),
            root=self.tmp_dir.base_dir,
            regex_outside_groups=True,
        )
        self.assert_files(self.tmp_dir.make_filenames())

    @pytest.mark.skipif(
        sys.platform == "win32",
        reason="Changing permission does not work on Windows (easily)",
    )
    def test_permission_warning(self, tmp_path: Path) -> None:
        tmp_dir = TmpDirectory(tmp_path)
        tmp_dir.create_dir("inaccessible")
        tmp_dir.create_file("inacessible/a.txt")

        (tmp_dir.base_dir / "inaccessible").chmod(0)

        finder = Finder("inaccessible/%(a:rgx=a).txt", root=tmp_dir.base_dir)
        with pytest.warns(UserWarning):
            finder.find_files()

    def test_bad_root_dir(self) -> None:
        finder = Finder(pattern_general.pattern, root=Path("non", "existent", "dir"))
        with pytest.raises(
            NotADirectoryError, match=r"^Root directory '.*?' is inaccessible"
        ):
            finder.find_files()

    def test_bad_file_type(self, tmp_path: Path) -> None:
        self.setup(tmp_path)
        self.finder.file_type = "zf"
        with pytest.raises(KeyError, match=r"Unknown file type key"):
            self.finder.find_files()

    def test_separator_in_group_regex_raises(self) -> None:
        sep = re.escape(os.sep)
        finder = Finder(f"A{os.sep}A%(foo:rgx=abc{sep}def).txt")
        sep = re.escape(os.sep)
        assert finder.get_regex() == rf"A{sep}A(abc{sep}def)\.txt"
        assert finder.get_regex_subdirs() == ["A", rf"A(abc{sep}def)\.txt"]

        with pytest.raises(ValueError):
            finder.find_files()

    def test_follow_symlink(self, tmp_path: Path) -> None:
        tmp_dir = TmpDirectory(tmp_path)
        files = []
        for f in [
            ("a0", "a00", "a00.file"),
            ("a0", "a01", "a01.file"),
            ("a1", "a10", "a10.file"),
            ("a1", "a11", "a11.file"),
        ]:
            files.append(tmp_dir.create_file(Path(*f)))

        # Finder base dir will be "a1", will not find two first files
        files = files[2:]

        (tmp_dir.base_dir / "a1" / "a12").symlink_to(tmp_dir.base_dir / "a1" / "a10")
        files.append(tmp_dir.base_dir / "a1" / "a12" / "a10.file")

        # follow_symlinks = False
        finder = Finder(
            rf"%(l1:rgx=a\d\d){os.sep}%(l2:rgx=a\d\d).file",
            root=tmp_dir.base_dir / "a1",
        )
        assert files[:2] == finder.get_files()

        finder = Finder(
            rf"%(l1:rgx=a\d\d){os.sep}%(l2:rgx=a\d\d).file",
            root=tmp_dir.base_dir / "a1",
            follow_symlinks=True,
        )
        assert sorted(files) == finder.get_files()

        # Add symlink going outside of base dir
        (tmp_dir.base_dir / "a1" / "a03").symlink_to(tmp_dir.base_dir / "a0" / "a00")
        files.append(tmp_dir.base_dir / "a1" / "a03" / "a00.file")

        # Add a misdirect (the different depth should not allow matching)
        (tmp_dir.base_dir / "a1" / "a04").symlink_to(tmp_dir.base_dir / "a0")
        finder = Finder(
            rf"%(l1:rgx=a\d\d){os.sep}%(l2:rgx=a\d\d).file",
            root=tmp_dir.base_dir / "a1",
            follow_symlinks=True,
        )
        assert sorted(files) == finder.get_files()

    def test_find_directories(self, tmp_path: Path) -> None:
        """Finder finds files and directories (if pattern allows)."""
        tmp_dir = TmpDirectory(tmp_path)

        files = []
        files.append(tmp_dir.create_dir(Path("A", "b0")))
        files.append(tmp_dir.create_file(Path("A", "b1")))

        finder = Finder(f"A{os.sep}b%(b:fmt=d)", root=tmp_dir.base_dir)
        assert finder.get_files() == sorted(files)

        finder = Finder(
            f"A{os.sep}b%(b:fmt=d)", root=tmp_dir.base_dir, scan_everything=True
        )
        assert finder.get_files() == sorted(files)

    def test_only_directories(self, tmp_path: Path) -> None:
        """Finder finds files and directories (if pattern allows)."""
        tmp_dir = TmpDirectory(tmp_path)

        files = []
        files.append(tmp_dir.create_dir(Path("A", "b0")))
        tmp_dir.create_file(Path("A", "b1"))

        finder = Finder(f"A{os.sep}b%(b:fmt=d){os.sep}", root=tmp_dir.base_dir)
        assert finder._file_type == "d"
        assert finder.get_files() == sorted(files)

        finder = Finder(
            f"A{re.escape(os.sep)}b%(b:fmt=d){re.escape(os.sep)}",
            root=tmp_dir.base_dir,
            regex_outside_groups=True,
        )
        assert finder._file_type == "d"
        assert finder.get_files() == sorted(files)

        finder = Finder(
            f"A{os.sep}b%(b:fmt=d){os.sep}", root=tmp_dir.base_dir, scan_everything=True
        )
        assert finder._file_type == "d"
        assert finder.get_files() == sorted(files)

        finder = Finder(f"A{os.sep}b%(b:fmt=d)", root=tmp_dir.base_dir)
        finder._file_type = "d"
        assert finder.get_files() == sorted(files)

    def test_only_files(self, tmp_path: Path) -> None:
        """Finder finds files and directories (if pattern allows)."""
        tmp_dir = TmpDirectory(tmp_path)

        files = []
        tmp_dir.create_dir(Path("A", "b0"))
        files.append(tmp_dir.create_file(Path("A", "b1")))

        finder = Finder(f"A{os.sep}b%(b:fmt=d)", root=tmp_dir.base_dir)
        finder.file_type = "f"
        assert finder.get_files() == sorted(files)


def flatten(nested: list[Any]) -> list[Path]:
    """Flatten a nested list of filenames."""
    out = []
    for elt in nested:
        if isinstance(elt, list):
            out.extend(flatten(elt))
        else:
            out.append(elt)
    return out


def nest_depth(nested: list[Any]) -> int:
    """Number of list levels in a nested list of filenames."""
    if not isinstance(nested, list) or not nested or not isinstance(nested[0], list):
        return 0
    return 1 + nest_depth(nested[0])


class TestFileScanNested:
    """Test nested filenames output."""

    tmp_dir: TmpDirectoryExample
    finder: Finder

    def setup_test(self, tmp_path: Path) -> None:
        self.tmp_dir = TmpDirectoryExample(tmp_path, create=True)
        for i in range(20):
            self.tmp_dir.create_file(f"invalid_files_{i}.ext", save=False)
        self.finder = self.tmp_dir.get_filefinder()
        assert len(self.finder.matches) == len(self.tmp_dir.files)

    @pytest.mark.parametrize(
        "nested",
        [
            pytest.param(["param"], id="param"),
            pytest.param(["Y"], id="year"),
            pytest.param(["option", "param"], id="option_param"),
            pytest.param(["param", "option", "Y", "m", "d"], id="all"),
            pytest.param([("Y", "m", "d")], id="date_tuple"),
            pytest.param(["date"], id="date"),
            pytest.param(["param", ("Y", "m", "d")], id="param_date_tuple"),
            pytest.param(["param", "date"], id="param_date"),
        ],
    )
    def test_nest(self, tmp_path: Path, nested: list[Any]) -> None:
        """Nested output contains all files, one level per nesting element."""
        self.setup_test(tmp_path)
        result = self.finder.get_files(relative=True, nested=nested)
        assert sorted(flatten(result)) == self.tmp_dir.files
        assert nest_depth(result) == len(nested)

    def test_nest_unknown_group(self, tmp_path: Path) -> None:
        self.setup_test(tmp_path)
        with pytest.raises(IndexError):
            self.finder.get_files(relative=True, nested=["nope"])

    def test_nest_by_hand(self, tmp_path: Path) -> None:
        """Check the exact nested output on a small hard-coded example."""
        tmp_dir = TmpDirectoryExample(
            tmp_path,
            dates=[dt.datetime(2000, 1, 1), dt.datetime(2001, 2, 2)],
            params=[0.0, 1.5],
            options=[None, 2],
        )
        finder = tmp_dir.get_filefinder()
        assert finder.get_files(relative=True, nested=["option", "param"]) == [
            [
                [
                    Path("2000", "test_2000-01-01_0.0.txt"),
                    Path("2001", "test_2001-02-02_0.0.txt"),
                ],
                [
                    Path("2000", "test_2000-01-01_1.5.txt"),
                    Path("2001", "test_2001-02-02_1.5.txt"),
                ],
            ],
            [
                [
                    Path("2000", "test_2000-01-01_0.0_02.txt"),
                    Path("2001", "test_2001-02-02_0.0_02.txt"),
                ],
                [
                    Path("2000", "test_2000-01-01_1.5_02.txt"),
                    Path("2001", "test_2001-02-02_1.5_02.txt"),
                ],
            ],
        ]


class TestFunctional:
    def test_find(self, tmp_path: Path) -> None:
        tmp_dir = TmpDirectoryExample(tmp_path)
        for i in range(20):
            tmp_dir.create_file(f"invalid_files_{i}.ext", save=False)

        pattern = tmp_dir.get_filefinder().pattern
        files = find(pattern, root=tmp_dir.base_dir, relative=True)
        ref_files = tmp_dir.files

        for f, f_ref in zip(files, ref_files, strict=True):
            assert f == f_ref

    def test_make_filename(self) -> None:
        pattern = pattern_general.pattern

        fixes: dict[str, Any] = {
            "fmt_int": 1,
            "fmt_str": "a+",
            "custom_rgx": "b+",
            "bool": True,
            "enum": "b+",
            "optional": None,
        }
        root = Path("base")
        expected = Path("A_01_a+_b+", "true.b+.txt")

        assert make_filename(pattern, root=root, **fixes) == root / expected
        assert make_filename(pattern, root=root, relative=True, **fixes) == expected


class TestLogList:
    def get_lines(self, caplog: LogCaptureFixture) -> list[str]:
        return [record.message for record in caplog.records]

    @pytest.mark.parametrize(
        "elements", [["a"], ["a", "b"], ["a", "b", "c"], ["a", "b", "c", "d"]]
    )
    def test_log_list_short(
        self, caplog: LogCaptureFixture, elements: list[str]
    ) -> None:
        caplog.set_level(logging.DEBUG)
        _log_list(logging.getLogger(), elements)
        assert self.get_lines(caplog) == [f"\t{elt}" for elt in elements]

    @pytest.mark.parametrize(
        "elements,expected",
        [
            (list("abcde"), ["\ta", "\tb", "\t...", "\te"]),
            (list("abcdfeg"), ["\ta", "\tb", "\t...", "\tg"]),
        ],
    )
    def test_log_list_long(
        self, caplog: LogCaptureFixture, elements: list[str], expected: list[str]
    ) -> None:
        caplog.set_level(logging.DEBUG)
        _log_list(logging.getLogger(), elements)
        assert self.get_lines(caplog) == expected

    def test_log_list_shorter(self, caplog: LogCaptureFixture) -> None:
        caplog.set_level(logging.DEBUG)
        _log_list(logging.getLogger(), ["a", "b", "c", "d"], max_log_lines=3)
        assert self.get_lines(caplog) == ["\ta", "\t...", "\td"]
