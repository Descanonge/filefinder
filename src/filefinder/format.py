"""Generate regex from string format, and parse strings.

Retrieve parameters of the format-string. (see `Format Mini Language Specification
<https://docs.python.org/3/library/string.html#formatspec>`__.) Those parameters are
then used to generate a regular expression, or to parse a string formed from the format.

Only 's', 'd', 'f', 'e' and 'E' formats types are supported.

The width of the format string is not respected when matching with a regular
expression.
"""

from __future__ import annotations

import re
from collections.abc import Generator, Sequence
from dataclasses import dataclass
from typing import Any, ClassVar, Self


class FormatError(Exception):
    """Error related to Format object."""


class FormatParsingError(FormatError):
    """Could not parse a format-string."""


class DangerousFormatError(FormatError):
    """Dangerous format-string leading to ambiguities."""


@dataclass
class FormatSpecs:
    """Parse format string."""

    format_string: str
    type: str
    fill: str | None = None
    align: str | None = None
    sign: str | None = None
    z: bool = False
    alternate: bool = False
    width: int | None = None
    grouping: str | None = None
    precision: int | None = None
    precision_grouping: str | None = None

    OPTIONS: ClassVar[tuple[str, ...]] = (
        "fill",
        "align",
        "sign",
        "alternate",
        "width",
        "grouping",
        "precision",
        "precision_grouping",
    )
    """Sequence of format options."""

    FORMAT_REGEX: ClassVar[re.Pattern] = re.compile(
        r"((?P<fill>.)?(?P<align>[<>=^]))?"
        r"(?P<sign>[-+ ])?"
        r"(?P<z>z)?(?P<alternate>#)?(?P<zero>0)?"
        r"(?P<width>\d+?)?"
        r"(?P<grouping>[,_])?"
        r"(\.(?P<precision>\d+?)?(?P<precision_grouping>[,_])?)?"
        r"(?P<type>[a-zA-Z])"
    )
    """The regular expression used to parse a format string.

    Follows the Format Specification Mini-Language.
    """

    @classmethod
    def from_string(cls, format_string: str) -> Self:
        """Parse specs from a format string."""
        m = cls.FORMAT_REGEX.fullmatch(format_string)
        if m is None:
            raise FormatParsingError(f"Format-string '{format_string}' not valid.")
        options: dict = m.groupdict()

        if options["width"] is not None:
            options["width"] = int(options["width"])
        if options["precision"] is not None:
            options["precision"] = int(options["precision"])

        options["z"] = options["z"] is not None
        options["alternate"] = options["alternate"] is not None

        zero = options.pop("zero") is not None
        if zero:
            if options["fill"] is None:
                options["fill"] = "0"
            if options["align"] is None and options["type"] != "s":
                options["align"] = "="

        return cls(format_string=format_string, **options)

    def __contains__(self, attr: str) -> bool:
        value = getattr(self, attr)
        if isinstance(value, bool):
            return value
        return value is not None

    def present_options(self) -> Generator[str]:
        """Return options that were specified in the format string.

        *ie* options that are not None or False.
        """
        for opt in self.OPTIONS:
            if opt in self:
                yield opt

    def get_options(self, options: Sequence[str]) -> dict[str, Any]:
        """Return dictionary of given options."""
        values = {}
        for opt in options:
            if opt not in self.OPTIONS:
                raise KeyError(f"Unknown format option '{opt}'.")
            value = getattr(self, opt)
            if value is not None:
                values[opt] = value
        return values


class Format:
    """Represent a format string.

    Can generate an appropriate regular expression, generate a string from a value, or
    parse such a string into a value. Parsing is done by first generating a regular
    expression with matching groups that can remove format-related characters.

    Instantiate via :meth:`from_string`.

    Parameters
    ----------
    format_string
        Format string (for instance ``04d``, ``s``, ``.2f``).
    typ
        Format type (one of ``sdfeE``).
    kwargs
        Options, depends on the format type.
    """

    ALLOWED_TYPES: str
    """Expected/allowed format type characters."""
    EXPECTED_OPTIONS: tuple[str, ...]
    """Expected/allowed options."""
    CLS_MAPPING: ClassVar[dict[str, type[Self]]] = {}
    """Mapping of format type character to Format subclasses.

    Automatically populated when a subclass defines a non-empty ALLOWED_TYPES attribute.
    """

    format_string: str
    type: str
    fill: str
    align: str
    width: int | None

    def __init__(self, format_string: str, typ: str, **kwargs: Any) -> None:
        raise NotImplementedError

    def __init_subclass__(cls) -> None:
        if hasattr(cls, "ALLOWED_TYPES") and cls.ALLOWED_TYPES:
            for typ in cls.ALLOWED_TYPES:
                cls.CLS_MAPPING[typ] = cls

    @classmethod
    def from_string(cls, format_string: str) -> Format:
        """Instantiate from a format string."""
        specs = FormatSpecs.from_string(format_string)
        if specs.type not in cls.CLS_MAPPING:
            raise FormatError(
                f"Invalid format type '{specs.type}', "
                f"expected one of {list(cls.CLS_MAPPING.keys())} ({format_string})."
            )
        type_cls = cls.CLS_MAPPING[specs.type]
        return type_cls.from_specs(specs)

    @classmethod
    def from_specs(cls, specs: FormatSpecs) -> Format:
        """Instantiate from a specs object."""
        for spec in specs.present_options():
            if spec not in cls.EXPECTED_OPTIONS:
                raise FormatError(
                    f"'{spec}' not allowed for format type '{cls.ALLOWED_TYPES}' "
                    f"({specs.format_string})."
                )

        return cls(
            specs.format_string, specs.type, **specs.get_options(cls.EXPECTED_OPTIONS)
        )

    def _validate(self) -> None:
        if self.type not in self.ALLOWED_TYPES:
            raise FormatError(
                f"Invalid format type '{self.type}', "
                f"expected one of {self.ALLOWED_TYPES} ({self.format_string})."
            )

    def __repr__(self) -> str:
        return f"{type(self).__name__}[{self.format_string}]"

    def format(self, value: Any) -> str:
        """Return formatted string of a value."""
        return f"{{:{self.format_string}}}".format(value)

    def get_fill_regex(self) -> str:
        """Return regex for matching fill characters."""
        return f"{re.escape(self.fill)}*"

    def add_outer_alignment(self, rgx: str) -> str:
        """Add necessary regex for alignment characters.

        If width is not specified, does nothing.
        """
        if self.width is None or self.align == "=":
            return rgx

        out = [rgx]
        fill_rgx = self.get_fill_regex()

        # value is right-aligned or center
        if self.align in ">^":
            out.insert(0, fill_rgx)

        # value is left-aligned or center
        if self.align in "<^":
            out.append(fill_rgx)

        return "".join(out)

    def parse(self, s: str) -> Any:
        """Parse string generated with this format into an appropriate value."""
        raise NotImplementedError

    def get_regex(self, *, capture: bool = False) -> str:
        """Generate a regular expression matching strings created with this format.

        Parameters
        ----------
        capture
            If true, add capturing groups that will be used to parse the value by
            selecting only relevant information. Default is false.
        """
        raise NotImplementedError


class FormatString(Format):
    """Represent a format string for strings (type s)."""

    ALLOWED_TYPES = "s"
    EXPECTED_OPTIONS = ("fill", "align", "width")

    type = "s"

    def __init__(
        self,
        format_string: str,
        typ: str,
        *,
        fill: str = " ",
        align: str = "<",
        width: int | None = None,
    ) -> None:
        self.format_string: str = format_string
        self.type: str = typ

        self.fill: str = fill
        self.align: str = align
        self.width: int | None = width

        self._validate()

    def _validate(self) -> None:
        super()._validate()
        if self.align == "=":
            raise FormatError(
                f"'=' alignment not allowed for format type 's' ({self.format_string})."
            )

    def parse(self, s: str) -> str:
        """Parse string generated with this format into an appropriate value."""
        pattern = self.get_regex(capture=True)
        m = re.fullmatch(pattern, s)
        if m is None:
            raise ValueError(
                f"Error parsing '{s}' with format '{self.format_string}' and "
                f"pattern '{pattern}'."
            )
        return m.group(1)

    def get_regex(self, *, capture: bool = False) -> str:
        """Generate a regular expression matching strings created with this format."""
        rgx = ".*?"
        if capture:
            rgx = f"({rgx})"
        return self.add_outer_alignment(rgx)


class FormatNumberAbstract(Format):
    """Represent a format string for numbers (type d, f, e, E)."""

    sign: str
    zero: bool
    alternate: bool
    grouping: str | None

    def _validate(self) -> None:
        super()._validate()

        if self.width == 0:
            raise FormatError("Width cannot be 0.")

        digits = list(map(str, range(10)))

        bad = [
            # digits fill with left or center align (-10xxx)
            self.fill in digits and self.align in "<^",
            # digits fill with right align if sign is absent (xxx-10)
            self.fill in digits and self.align == ">" and self.sign == "-",
            # non-zero digits fill with padding after sign (-xxx10)
            self.fill in digits[1:] and self.align == "=",
            # negative sign fill if sign is not always present (----10)
            self.fill == "-" and self.align in ">^=" and self.sign == "-",
        ]
        if self.width is not None and any(bad):
            raise DangerousFormatError(
                f"Dangerous combination of fill character '{self.fill}', "
                f"alignment '{self.align}' and sign '{self.sign}' for "
                f"format '{self.format_string}'"
            )

    def prepare_parse(self, s: str) -> str:
        """Remove special characters.

        Remove characters that throw off int() and float() parsing: fill/alignment
        characters and grouping symbols.

        Returns
        -------
        s
            a string ready to be casted to the appropriate type.
        """
        pattern = self.get_regex(capture=True)
        m = re.fullmatch(pattern, s)
        if m is None:
            raise ValueError(
                f"Error parsing '{s}' with format '{self.format_string}' and "
                f"pattern '{pattern}'."
            )
        # join all capturing groups (sign, number)
        s = "".join(m.groups(""))
        # remove grouping characters
        s = re.sub("[,_]", "", s)
        return s

    def get_left_of_decimal(self) -> str:
        """Get regex for the numbers left of decimal point.

        Will deal with grouping if present.
        """
        if self.grouping:
            rgx = rf"\d?\d?\d(?:{self.grouping}\d{{3}})*"
        else:
            rgx = r"\d+"
        return rgx

    def get_sign_regex(self, *, capture: bool = False) -> str:
        """Get sign regex with appropriate zero padding."""
        if self.sign == "-":
            rgx = "-?"
        elif self.sign == "+":
            rgx = r"[+-]"
        elif self.sign == " ":
            rgx = r"[\s-]"
        else:
            raise FormatError("Sign not in {+- }")

        if capture:
            rgx = f"({rgx})"

        # padding is added between sign and numbers
        if self.width is not None and self.align == "=":
            rgx = rgx + self.get_fill_regex()
        return rgx


class FormatInteger(FormatNumberAbstract):
    """Represent a format string for integers (type d)."""

    ALLOWED_TYPES = "d"
    EXPECTED_OPTIONS = ("fill", "align", "sign", "alternate", "width", "grouping")

    def __init__(
        self,
        format_string: str,
        typ: str,
        *,
        fill: str = " ",
        align: str = ">",
        sign: str = "-",
        alternate: bool = False,
        width: int | None = None,
        grouping: str | None = None,
    ) -> None:
        self.format_string = format_string
        self.type = typ

        self.fill = fill
        self.align = align
        self.sign = sign
        self.alternate = alternate
        self.width = width
        self.grouping = grouping

        self._validate()

    def parse(self, s: str) -> int:
        """Parse string generated with format."""
        s = self.prepare_parse(s)
        return int(s)

    def get_regex(self, *, capture: bool = False) -> str:
        """Generate regex from format string."""
        rgx = self.get_sign_regex(capture=capture)
        number = self.get_left_of_decimal()
        if capture:
            number = f"({number})"
        rgx += number
        return self.add_outer_alignment(rgx)


class FormatFloat(FormatNumberAbstract):
    """Represent a format string for floats (type f, e, E)."""

    ALLOWED_TYPES = "feE"

    EXPECTED_OPTIONS = (
        "fill",
        "align",
        "sign",
        "alternate",
        "width",
        "grouping",
        "precision",
        "precision_grouping",
    )

    def __init__(  # noqa: PLR0913
        self,
        format_string: str,
        typ: str,
        *,
        fill: str = " ",
        align: str = ">",
        sign: str = "-",
        alternate: bool = False,
        width: int | None = None,
        grouping: str | None = None,
        precision: int = 6,
        precision_grouping: str | None = None,
    ) -> None:
        self.format_string = format_string
        self.type = typ

        self.fill = fill
        self.align = align
        self.sign = sign
        self.alternate = alternate
        self.width = width
        self.grouping = grouping
        self.precision = precision
        self.precision_grouping = precision_grouping

        self._validate()

    def get_right_of_decimal(self) -> str:
        """Return regex for numbers after decimal points.

        Including the decimal point itself. It will respect 'alternate' option and
        the specified precision.
        """
        rgx = ""
        if self.precision != 0 or self.alternate:
            rgx += r"\."
        if self.precision != 0:
            if self.precision_grouping:
                n_groups = self.precision // 3
                n_lone_digits = self.precision % 3
                to_join = [r"\d{3}"] * n_groups
                if n_lone_digits > 0:
                    to_join.append(rf"\d{{{n_lone_digits}}}")
                rgx += self.precision_grouping.join(to_join)
            else:
                rgx += rf"\d{{{self.precision:d}}}"
        return rgx

    def parse(self, s: str) -> float:
        """Parse string generated with format."""
        s = self.prepare_parse(s)
        return float(s)

    def get_left_of_decimal(self) -> str:
        r"""Get regex for the numbers left of decimal point.

        Will deal with grouping if present. For eE formats: there can only be grouping
        for '0=' alignment, and groupings can only be ``00\d``.
        """
        if self.type == "f":
            return super().get_left_of_decimal()
        if self.grouping and self.fill == "0" and self.align == "=":
            return rf"0?0?\d(?:{self.grouping}00\d)*"
        return r"\d"

    def get_regex(self, *, capture: bool = False) -> str:
        """Generate a regular expression matching strings created with this format."""
        if self.type == "f":
            rgx = self.get_sign_regex(capture=capture)
            number = self.get_left_of_decimal() + self.get_right_of_decimal()
            if capture:
                number = f"({number})"
            rgx += number

            return self.add_outer_alignment(rgx)

        if self.type not in "eE":
            raise AssertionError(
                f"Expected eE format type at this point (received '{self.type}')"
            )
        rgx = self.get_sign_regex(capture=capture)
        number = (
            self.get_left_of_decimal()
            + self.get_right_of_decimal()
            + rf"{self.type}[+-]\d{{2,3}}"
        )
        if capture:
            number = f"({number})"
        rgx += number
        return self.add_outer_alignment(rgx)
