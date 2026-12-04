"""Group and pattern-related strategies."""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, TypeVar

import hypothesis.strategies as st
from hypothesis import example

from filefinder.dates import DateElement
from filefinder.group import Group, GroupSpecs

from . import Drawer, form, text
from .format_generation import FormatSpecs, StFormat


@dataclass
class GroupSpecsDrawn:
    """Store group specs and generate a definition."""

    name: str = ""
    """Group name."""
    fmt: str = ""
    """Format spec."""
    fmt_struct: FormatSpecs | None = None
    """Corresponding format specs. None if no format spec is given."""
    rgx: str = ""
    """Regex spec."""
    bool_elts: tuple[str, str] = ("", "")
    """Bool elements of a bool spec."""
    bool_elts_sep: str = ":"
    """Bool elements separator (either colon or empty)"""
    enum_elts: list[str] = field(default_factory=list)
    """Enum elements."""
    opt: bool = False
    """Option flag."""
    pre: str = ""
    """Prefix"""
    post: str = ""
    """Suffix"""
    ordered_specs: list[str] = field(default_factory=list)
    """List of specs and flags received, in order."""

    def __str__(self) -> str:
        try:
            return self.definition
        except Exception:
            return super().__str__()

    def __contains__(self, key: str) -> bool:
        return key in self.ordered_specs

    @property
    def options(self) -> dict[bool, str]:
        return dict(zip([True, False], self.bool_elts, strict=True))

    def is_valid(self) -> bool:
        """Return if Group object can be constructed."""
        try:
            Group.from_string(self.definition)
        except Exception:
            return False
        return True

    def get_regex(self, *, matching: bool = False) -> str:
        if "rgx" in self:
            rgx = self.rgx
        elif "bool" in self:
            rgx = "|".join(re.escape(x) for x in self.bool_elts)
        elif "enum" in self:
            rgx = "|".join(re.escape(x) for x in self.enum_elts)
        elif "fmt" in self:
            assert self.fmt_struct is not None
            rgx = self.fmt_struct.get_regex(capture=False)
        else:
            # group definiton was empty
            rgx = ".*?"

        if matching:
            rgx = re.escape(self.pre) + rgx + re.escape(self.post)
            if "opt" in self:
                rgx = f"(?:{rgx})?"
            rgx = f"({rgx})"

        return rgx

    @property
    def definition(self) -> str:
        """Return string definition of group, as would be given by user."""
        out = self.name
        for spec in self.ordered_specs:
            if spec in ["fmt", "rgx", "pre", "post"]:
                out += f":{spec}={getattr(self, spec)}"
            elif spec == "opt":
                out += f":{spec}"
            elif spec == "bool":
                a, b = self.bool_elts
                out += f":bool={a}{self.bool_elts_sep}{b}"
            elif spec == "enum":
                out += f":enum={'|'.join(self.enum_elts)}"
            else:
                raise ValueError(f"Unknown spec '{spec}'")

        return out

    def get_value_strategy(self) -> st.SearchStrategy:
        """Return strategy of appropriate values for this group."""
        if "bool" in self:
            return st.booleans()
        if "enum" in self:
            return st.sampled_from(list(self.enum_elts))
        if "fmt" in self and self.fmt_struct is not None:
            return self.fmt_struct.get_value_strategy()
        # Default is s format
        return FormatSpecs(kind="s").get_value_strategy()
        raise RuntimeError(
            "Group definition should contain at least bool, enum, or fmt."
        )


@dataclass
class GroupValue(GroupSpecsDrawn):
    """Store group specs and one accompanying value."""

    value: Any = None


@dataclass
class GroupValues(GroupSpecsDrawn):
    """Store group specs and multiple accompanying values."""

    values: list[Any] = field(default_factory=list)


G = TypeVar("G", bound=GroupSpecsDrawn)


class StGroup:
    """Store group related strategies."""

    @classmethod
    def name(cls) -> st.SearchStrategy[str]:
        """Strategy for group name."""
        strat = text(exclude_characters=":()", min_size=1)
        strat = strat.filter(lambda s: s not in DateElement.registered())
        strat = strat.filter(lambda s: s != "date")
        strat = strat.filter(lambda s: "__" not in s)
        return strat

    @classmethod
    def rgx(cls) -> st.SearchStrategy[str]:
        r"""Choose a valid regex.

        Some special characters are excluded:

        * ^, $, \A and \Z (start and end of string)
        * parenthesis to avoid unbalanced group definition
        """

        def is_valid(rgx: str) -> bool:
            try:
                re.compile(rgx)
            except Exception:
                return False
            return True

        strat = text(exclude_characters=r"()^$\A\Z", min_size=1).filter(is_valid)
        return strat

    @classmethod
    def fmt(cls, kind: str = "sdfeE") -> st.SearchStrategy[FormatSpecs]:
        """Choose a valid format."""
        return StFormat.format(kind=kind, for_pattern=True)

    @classmethod
    def bool_elts(cls) -> st.SearchStrategy[tuple[str, str]]:
        """Choose two different strings. The first one is not empty."""
        strat_a = text(exclude_characters=":()", min_size=1)
        strat_b = text(exclude_characters=":()", min_size=0)

        # In bool=a:b, if :b could be interpreted as another spec
        strat_b = strat_b.filter(
            lambda s: s not in GroupSpecs.KEYVALS + GroupSpecs.FLAGS
        )

        @st.composite
        def strat(draw: Drawer) -> tuple[str, str]:
            a = draw(strat_a)
            b = draw(strat_b.filter(lambda x: x != a))
            return a, b

        return strat()

    @classmethod
    def filter_contain_spec(
        cls, strat: st.SearchStrategy[str]
    ) -> st.SearchStrategy[str]:
        """Filter strategy to avoid text containing specs.

        Since we are not excluding character :, it can generate text that could be
        interpreted as another spec (:bool, :opt, ...). This filters possibility.
        """
        return strat.filter(
            lambda s: all(
                f":{spec}" not in s for spec in GroupSpecs.KEYVALS + GroupSpecs.FLAGS
            )
        )

    @classmethod
    def enum_elts(cls) -> st.SearchStrategy[list[str]]:
        """Choose valid strings."""
        strat = text(exclude_characters="()|", min_size=1)
        strat = cls.filter_contain_spec(strat)
        return st.lists(strat, min_size=1)

    @classmethod
    def pre_post(cls) -> st.SearchStrategy[str]:
        return cls.filter_contain_spec(text(exclude_characters="()", min_size=1))

    @classmethod
    def _group(
        cls,
        group_type: type[G],
        *,
        name: str | None = None,
        include: Sequence[str] | None = None,
        exclude: Sequence[str] | None = None,
        fmt_kind: str = "sdfeE",
    ) -> st.SearchStrategy[G]:
        if exclude is None:
            exclude = []
        if include is None:
            include = []
        if set(exclude) & set(include):
            raise ValueError("A specs cannot be in both include and ignore.")

        specs_exclusive = {"fmt", "bool", "enum"} - set(exclude)
        specs_opt = {"rgx", "pre", "post", "opt"} - set(exclude)

        @st.composite
        def strat(draw: Drawer, fmt_kind: str) -> G:
            # select the specs to use
            chosen_opt = draw(st.sets(st.sampled_from(list(specs_opt))))
            chosen_exclusive = draw(
                st.sets(st.sampled_from(list(specs_exclusive)), max_size=1)
            )
            chosen = chosen_opt | chosen_exclusive | set(include)
            # Randomize order
            chosen_ordered = draw(st.permutations(list(chosen)))

            args: dict[str, Any] = {}
            args["name"] = name if name is not None else draw(cls.name())

            if "fmt" in chosen:
                args["fmt_struct"] = draw(cls.fmt(kind=fmt_kind))
                args["fmt"] = args["fmt_struct"].format_string

            if "bool" in chosen:
                args["bool_elts"] = draw(cls.bool_elts())
                if args["bool_elts"][1]:
                    args["bool_elts_sep"] = ":"
                else:
                    args["bool_elts_sep"] = draw(st.sampled_from(["", ":"]))

            if "enum" in chosen:
                args["enum_elts"] = draw(cls.enum_elts())

            if "rgx" in chosen:
                args["rgx"] = draw(cls.rgx())

            if "pre" in chosen:
                args["pre"] = draw(cls.pre_post())

            if "post" in chosen:
                args["post"] = draw(cls.pre_post())

            if "opt" in chosen:
                args["opt"] = True

            return group_type(**args, ordered_specs=chosen_ordered)

        return strat(fmt_kind)

    @classmethod
    def group(cls, **kwargs: Any) -> st.SearchStrategy[GroupSpecsDrawn]:
        """Generate group structure.

        Specs (fmt, rgx, bool, opt) are put in any order, and not necessarily drawn.

        Parameters
        ----------
        ignore
            List of specs to not draw
        fmt_kind
            Kinds of format to generate.
        parsable:
            If true, group is made to be able to generate a value and parse it back.
            Spec `rgx` is removed if `bool`, `enum` or `fmt` is present. No format of
            type 's' is generated.

        """
        return cls._group(GroupSpecsDrawn, **kwargs)

    @classmethod
    def group_value(cls, **kwargs: Any) -> st.SearchStrategy[GroupValue]:
        @st.composite
        def strat(draw: Drawer) -> GroupValue:
            specs = draw(cls._group(GroupValue, **kwargs))
            value = draw(specs.get_value_strategy())
            specs.value = value
            return specs

        return strat()

    @classmethod
    def group_values(
        cls, min_n_value: int = 1, max_n_value: int | None = None, **kwargs: Any
    ) -> st.SearchStrategy[GroupValues]:
        @st.composite
        def strat(draw: Drawer) -> GroupValues:
            specs = draw(cls._group(GroupValues, **kwargs))
            values = draw(
                st.lists(
                    specs.get_value_strategy(),
                    min_size=min_n_value,
                    max_size=max_n_value,
                    unique=True,
                )
            )
            specs.values = values
            return specs

        return strat()


class GroupSpecsExamples:
    def __init__(self) -> None:
        self.examples: dict[str, GroupSpecsDrawn] = {}

    def add(self, definition: str, specs: GroupSpecsDrawn, regex: str) -> None:
        assert specs.definition == definition
        assert specs.get_regex() == regex
        self.examples[specs.name] = specs

    def test(self, func: Callable) -> Callable:
        for e in self.examples.values():
            func = example(e)(func)
        return func

    def get_group(self, name: str) -> Group:
        return Group.from_string(self.examples[name].definition)


examples = GroupSpecsExamples()


## Format
examples.add(
    "fmt_int:fmt=02d",
    GroupSpecsDrawn(
        "fmt_int",
        fmt="02d",
        fmt_struct=FormatSpecs(width=2, fill="0", kind="d", align="="),
        ordered_specs=["fmt"],
    ),
    regex=r"-?0*\d+",
)

examples.add(
    "fmt_float:fmt=.1f",
    GroupSpecsDrawn(
        "fmt_float",
        fmt=".1f",
        fmt_struct=FormatSpecs(precision=1, kind="f"),
        ordered_specs=["fmt"],
    ),
    regex=r"-?\d+\.\d{1}",
)

examples.add(
    "fmt_str:fmt=s",
    GroupSpecsDrawn(
        "fmt_str",
        fmt="s",
        fmt_struct=FormatSpecs(),
        ordered_specs=["fmt"],
    ),
    regex=r".*?\ *",
)

## Boolean
examples.add(
    "bool_basic:bool=a:b",
    GroupSpecsDrawn(
        "bool_basic",
        bool_elts=("a", "b"),
        ordered_specs=["bool"],
    ),
    regex="a|b",
)

examples.add(
    "bool_empty_false:bool=a:",
    GroupSpecsDrawn(
        "bool_empty_false",
        bool_elts=("a", ""),
        ordered_specs=["bool"],
    ),
    regex="a|",
)

examples.add(
    "bool_no_false:bool=a",
    GroupSpecsDrawn(
        "bool_no_false",
        bool_elts=("a", ""),
        bool_elts_sep="",
        ordered_specs=["bool"],
    ),
    regex="a|",
)

## Enum
examples.add(
    "enum_one:enum=a",
    GroupSpecsDrawn(
        "enum_one",
        enum_elts=["a"],
        ordered_specs=["enum"],
    ),
    regex="a",
)

examples.add(
    "enum_two:enum=enuma|enumb",
    GroupSpecsDrawn(
        "enum_two",
        enum_elts=["enuma", "enumb"],
        ordered_specs=["enum"],
    ),
    regex="enuma|enumb",
)

examples.add(
    "enum_three:enum=0|1.5|2",
    GroupSpecsDrawn(
        "enum_three",
        enum_elts=["0", "1.5", "2"],
        ordered_specs=["enum"],
    ),
    regex=r"0|1\.5|2",
)


## Prefix/Suffix
examples.add(
    "prefix_int:fmt=02d:pre=_",
    GroupSpecsDrawn(
        "prefix_int",
        fmt="02d",
        fmt_struct=FormatSpecs(width=2, fill="0", kind="d", align="="),
        pre="_",
        ordered_specs=["fmt", "pre"],
    ),
    regex=r"-?0*\d+",
)

examples.add(
    "suffix_str:fmt=s:post=_",
    GroupSpecsDrawn(
        "suffix_str",
        fmt="s",
        fmt_struct=FormatSpecs(),
        post="_",
        ordered_specs=["fmt", "post"],
    ),
    regex=r".*?\ *",
)

examples.add(
    "prefix_bool:bool=a:b:pre=_",
    GroupSpecsDrawn(
        "prefix_bool",
        bool_elts=("a", "b"),
        pre="_",
        ordered_specs=["bool", "pre"],
    ),
    regex="a|b",
)

examples.add(
    "prefix_enum:enum=a|b|c:pre=_",
    GroupSpecsDrawn(
        "prefix_enum",
        enum_elts=["a", "b", "c"],
        pre="_",
        ordered_specs=["enum", "pre"],
    ),
    regex="a|b|c",
)

examples.add(
    "prefix_rgx:rgx=.*:pre=_",
    GroupSpecsDrawn(
        "prefix_rgx",
        rgx=".*",
        pre="_",
        ordered_specs=["rgx", "pre"],
    ),
    regex=".*",
)

examples.add(
    "prefix_opt:rgx=.*:pre=_:opt",
    GroupSpecsDrawn(
        "prefix_opt",
        rgx=".*",
        pre="_",
        opt=True,
        ordered_specs=["rgx", "pre", "opt"],
    ),
    regex=".*",
)

## Regex

examples.add(
    "custom_rgx:rgx=.*",
    GroupSpecsDrawn(
        "custom_rgx",
        rgx=".*",
        ordered_specs=["rgx"],
    ),
    regex=".*",
)


examples.add(
    "rgx_override:rgx=.*:fmt=02d",
    GroupSpecsDrawn(
        "rgx_override",
        rgx=".*",
        fmt="02d",
        fmt_struct=FormatSpecs(width=2, fill="0", kind="d"),
        ordered_specs=["rgx", "fmt"],
    ),
    regex=".*",
)

## Others
examples.add(
    "optional:rgx=.*:opt",
    GroupSpecsDrawn(
        "optional",
        rgx=".*",
        opt=True,
        ordered_specs=["rgx", "opt"],
    ),
    regex=".*",
)
