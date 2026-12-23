"""Format-related utilities and strategies."""

import math
import sys
from dataclasses import dataclass
from typing import Any

from hypothesis import strategies as st

from filefinder.format import Format, FormatError

from . import Drawer, form, text


@dataclass
class FormatSpecsDrawn:
    """Store format specs and generate format string."""

    fill: str | None = None
    align: str | None = None
    sign: str | None = None
    alternate: bool = False
    z: bool = False
    grouping: str | None = None
    zero: bool = False
    width: int | None = None
    precision: int | None = None
    precision_grouping: str | None = None
    type: str = "s"

    def __str__(self) -> str:
        return self.format_string

    @property
    def format_string(self) -> str:
        """Generate a format string from instance parameters."""
        fmt = ""

        fill = self.fill if self.fill is not None else ""
        align = self.align if self.align is not None else ""
        sign = self.sign if self.sign is not None else ""
        width = f"{self.width:d}" if self.width is not None else ""
        precision = f"{self.precision:d}" if self.precision is not None else ""
        grouping = self.grouping if self.grouping is not None else ""
        precision_grouping = (
            self.precision_grouping if self.precision_grouping is not None else ""
        )

        zero = "0" if self.zero else ""
        z = "z" if self.z else ""
        alternate = "#" if self.alternate else ""

        if align:
            fmt += fill + align

        if self.type == "s":
            fmt += z + zero + width + "s"
            return fmt

        fmt += sign + z + alternate + zero + width + grouping

        if self.type in "feE" and (precision or precision_grouping):
            fmt += "." + precision + precision_grouping

        return fmt + self.type

    def is_valid(self) -> bool:
        """Return if format string is valid according to Format object."""
        try:
            Format.from_string(self.format_string)
        except FormatError:
            return False
        return True

    def get_regex(self, *, capture: bool = False) -> str:
        return Format.from_string(self.format_string).get_regex(capture=capture)

    def get_value_strategy(self) -> st.SearchStrategy[str | int | float]:
        """Return appropriate strategy for this format instance.

        Take into account precision.
        """
        strat: st.SearchStrategy

        # Integers
        if self.type == "d":
            return st.integers()

        # String
        if self.type == "s":
            strat = text()
            # do not allow fill character (if it exists) on the edges of the string
            # this gives ambiguous parsing
            if self.align:
                fill = " "
                if self.zero:
                    fill = "0"
                if self.fill is not None:
                    fill = self.fill
                strat = strat.map(lambda s: form(self.format_string, s).strip(fill))
            return strat

        # Floats
        strat = st.floats(allow_nan=False, allow_infinity=False)
        # f formats can produce very long strings, not good
        if self.type == "f":
            # threshold can be adjusted
            strat = strat.filter(lambda x: abs(x) < 1e5)
        # take precision into account
        precision = self.precision if self.precision is not None else 6
        strat = strat.map(lambda x: float(form(f".{precision}{self.type}", x)))
        # truncation can push a very high number above float limit
        strat = strat.filter(math.isfinite)
        return strat


class StFormat:
    """Store format-related strategies."""

    @classmethod
    def align(cls, typ: str = "d") -> st.SearchStrategy[str]:
        samples = ["<", ">", "^"]
        if typ != "s":
            samples.append("=")
        return st.sampled_from(samples)

    @classmethod
    def sign(cls) -> st.SearchStrategy[str]:
        return st.sampled_from(["+", "-", " "])

    @classmethod
    def alternate(cls) -> st.SearchStrategy[bool]:
        return st.just(True)  # noqa: FBT003

    @classmethod
    def z(cls) -> st.SearchStrategy[bool]:
        return st.just(True)  # noqa: FBT003

    @classmethod
    def zero(cls) -> st.SearchStrategy[bool]:
        return st.just(True)  # noqa: FBT003

    @classmethod
    def grouping(cls) -> st.SearchStrategy[str]:
        return st.sampled_from([",", "_"])

    @classmethod
    def width(cls) -> st.SearchStrategy[int]:
        return st.integers(1, 32)

    @classmethod
    def precision(cls) -> st.SearchStrategy[int]:
        return st.integers(0, 32)

    @classmethod
    def precision_grouping(cls) -> st.SearchStrategy[str]:
        return st.sampled_from([",", "_"])

    @classmethod
    def fill(cls, *, for_pattern: bool = False) -> st.SearchStrategy[str]:
        """Strategy for fill characters.

        '{}' characters are excluded to avoid format-calls issues. Other characters are
        excluded using :func:`build_exclude`.
        """
        exclude = ["%", "(", ")"] if for_pattern else []
        exclude += ["{", "}", "-"]
        return text(
            exclude_characters=exclude,
            exclude_categories=["Cc", "Nd"],
            min_size=1,
            max_size=1,
        )

    @classmethod
    def format(
        cls, typ: str = "sdfeE", *, for_pattern: bool = False
    ) -> st.SearchStrategy[FormatSpecsDrawn]:
        """Generate a full format string.

        Parameters
        ----------
        kind
            List of types of format to choose from.
        for_pattern
            If True, make sure the format can be used in a pattern.
        """

        @st.composite
        def comp(draw: Drawer) -> FormatSpecsDrawn:
            if len(typ) > 1:
                drawn_type = draw(st.sampled_from(typ))
            else:
                drawn_type = typ

            specs = ["fill", "align", "zero", "width"]
            if drawn_type != "s":
                specs += ["sign", "alternate", "grouping"]
                if drawn_type in "feE":
                    specs += ["z", "precision"]
                    if sys.version_info >= (3, 14):
                        specs.append("precision_grouping")

            to_draw = draw(st.sets(st.sampled_from(specs)))
            if "fill" in to_draw:
                to_draw.add("align")

            params: dict[str, Any] = {}
            if "fill" in to_draw:
                to_draw.remove("fill")
                params["fill"] = draw(cls.fill(for_pattern=for_pattern))
            if "align" in to_draw:
                to_draw.remove("align")
                align = draw(cls.align(typ=drawn_type))
                # avoid dangerous formats, this does remove more formats than necessary
                if drawn_type in "dfeE" and "zero" in specs:
                    align = "="
                params["align"] = align

            for spec in to_draw:
                params[spec] = draw(getattr(cls, spec)())

            return FormatSpecsDrawn(type=drawn_type, **params)

        strat = comp()

        return strat

    @classmethod
    def value(
        cls, st_specs: st.SearchStrategy[FormatSpecsDrawn]
    ) -> st.SearchStrategy[Any]:
        """Return strategy for value corresponding to a given format-specs strategy."""

        @st.composite
        def strat(draw: Drawer) -> Any:
            specs = draw(st_specs)
            strat = specs.get_value_strategy()
            return draw(strat)

        return strat()

    @classmethod
    def format_and_value(
        cls, typ: str = "sdfeE", *, for_pattern: bool = False
    ) -> tuple[st.SearchStrategy[FormatSpecsDrawn], st.SearchStrategy[Any]]:
        """Return a strategy for a format and the corresponding value strategy."""
        specs = st.shared(cls.format(typ=typ, for_pattern=for_pattern))
        value = cls.value(specs)
        return specs, value
