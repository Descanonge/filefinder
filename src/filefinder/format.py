"""Generate regex from string format, and parse strings.

Retrieve parameters of the format-string. (see `Format Mini Language Specification
<https://docs.python.org/3/library/string.html#formatspec>`__.) Thoses parameters are
then used to generate a regular expression, or to parse a string formed from the format.

Only 's', 'd', 'f', 'e' and 'E' formats types are supported.

The width of the format string is not respected when matching with a regular
expression.
"""

import re
from collections.abc import Mapping
from typing import Any

FORMAT_REGEX = (
    r"((?P<fill>.)?(?P<align>[<>=^]))?"
    r"(?P<sign>[-+ ])?"
    r"(?P<z>z)?(?P<alternate>#)?(?P<zero>0)?"
    r"(?P<width>\d+?)?"
    r"(?P<grouping>[,_])?"
    r"(?P<precision>\.\d+?)?"
    r"(?P<type>[a-zA-Z])"
)
"""The regular expression used to parse a format string.

Follows the Format Specification Mini-Language.
``[[fill]align][sign]["z"]["#"]["0"][width][grouping_option]["." precision][type]``
"""
FORMAT_PATTERN = re.compile(FORMAT_REGEX)


class FormatError(Exception):
    """Error related to Format object."""


class FormatParsingError(FormatError):
    """Could not parse a format-string."""


class DangerousFormatError(FormatError):
    """Dangerous format-string leading to ambiguities."""


class InvalidFormatTypeError(FormatError):
    """Unsupported type of format-string."""


class FormatAbstract:
    """Represent a format string.

    Can generate an appropriate regular expression, generate a string from a value, or
    parse such a string into a value. Parsing is done by first generating a regular
    expression with matching groups that can remove format-related characters.

    Users are not meant to instanciate those objects directly, use :func:`Format`
    instead.

    Parameters
    ----------
    format_string
        Format string (for instance ``04d``, ``s``, ``.2f``).
    params
        Mapping of options/parameters of the format mini-language to their values.
        (type, fill, align, sign, alternate, zero, width, grouping, precision).
        They should not contain None values.
    """

    ALLOWED_TYPES = "sdfeE"

    def __init__(self, format_string: str, params: Mapping[str, Any]) -> None:
        self.format_string: str = format_string

        self.type: str = params["type"]
        """Format type (sdfeE)."""
        self.fill: str = params["fill"]
        """Fill character."""
        self.align: str = params["align"]
        """Alignment specification (<>=^)."""
        self.sign: str = params["sign"]
        """Sign (-+ or space)."""
        self.alternate: bool = params["alternate"]
        """Alternate form."""
        self.zero: bool = params["zero"]
        """Coerce float to positive zero after rounding to format precision."""
        self.width: int = params["width"]
        """Width of the string."""
        self.grouping: str = params["grouping"]
        """Grouping character for integers (,_ or empty)."""
        self.precision: int = params["precision"]
        """Precision for floats."""

        if self.type not in self.ALLOWED_TYPES:
            raise InvalidFormatTypeError(
                f"Invalid format type '{self.type}', "
                f"expected one of {self.ALLOWED_TYPES}."
            )

    def __repr__(self) -> str:
        return f"{type(self).__name__}[{self.format_string}]"

    def format(self, value: Any) -> str:
        """Return formatted string of a value."""
        return f"{{:{self.format_string}}}".format(value)

    def get_fill_regex(self) -> str:
        """Return regex for matching fill characters."""
        return f"{re.escape(self.fill)}*"

    def add_outer_alignement(self, rgx: str) -> str:
        """Add necessary regex for alignement characters.

        If width is not specified, does nothing.
        """
        if self.width == 0 or self.align == "=":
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


class FormatString(FormatAbstract):
    """Represent a format string for strings (type s)."""

    ALLOWED_TYPES = "s"

    type = "s"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)

        if self.align == "=":
            raise FormatError("'=' alignement not allowed for string format.")
        if self.alternate:
            raise FormatError("Alternate form (#) not allowed for string format.")
        if self.grouping:
            raise FormatError("Grouping not allowed for string format.")
        if self.sign:
            raise FormatError("Sign not allowed for string format.")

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
        return self.add_outer_alignement(rgx)


class FormatNumberAbstract(FormatAbstract):
    """Represent a format string for numbers (type d, f, e, E)."""

    ALLOWED_TYPES = "dfeE"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.reject_unparsable()

    def reject_unparsable(self) -> None:
        """Reject unparsable formats."""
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
        if self.width > 0 and any(bad):
            raise DangerousFormatError(
                f"Dangerous combination of fill character '{self.fill}', "
                f"alignement '{self.align}' and sign '{self.sign}' for "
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
        """Get sign regex with approprite zero padding."""
        if self.sign == "-":
            rgx = "-?"
        elif self.sign == "+":
            rgx = r"[+-]"
        elif self.sign == " ":
            rgx = r"[\s-]"
        else:
            raise KeyError("Sign not in {+- }") from FormatError

        if capture:
            rgx = f"({rgx})"

        # padding is added between sign and numbers
        if self.width > 0 and self.align == "=":
            rgx = rgx + self.get_fill_regex()
        return rgx


class FormatInteger(FormatNumberAbstract):
    """Represent a format string for integers (type d)."""

    ALLOWED_TYPES = "d"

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
        return self.add_outer_alignement(rgx)


class FormatFloat(FormatNumberAbstract):
    """Represent a format string for floats (type f, e, E)."""

    ALLOWED_TYPES = "feE"

    def get_right_of_decimal(self) -> str:
        """Return regex for numbers after decimal points.

        Including the decimal point itself. It will respect 'alternate' option and
        the specified precision.
        """
        rgx = ""
        if self.precision != 0 or self.alternate:
            rgx += r"\."
        if self.precision != 0:
            rgx += rf"\d{{{self.precision:d}}}"
        return rgx

    def parse(self, s: str) -> float:
        """Parse string generated with format."""
        s = self.prepare_parse(s)
        return float(s)

    def get_left_of_decimal(self) -> str:
        r"""Get regex for the numbers left of decimal point.

        Will deal with grouping if present. For eE formats: there can only be grouping
        for '0=' alignement, and groupings can only be ``00\d``.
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

            return self.add_outer_alignement(rgx)

        if self.type not in "eE":
            raise RuntimeError(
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
        return self.add_outer_alignement(rgx)


FORMAT_CLASSES: dict[str, type[FormatAbstract]] = {
    "s": FormatString,
    "d": FormatInteger,
    "f": FormatFloat,
    "e": FormatFloat,
    "E": FormatFloat,
}


def Format(format_string: str) -> FormatAbstract:  # noqa: N802
    """Parse format parameters and return appropriate Format object.

    Parameters
    ----------
    format_string
        Format string following Python :ref:`formatspec`.

    Returns
    -------
    format_obj
        The appropriate :class:`FormatAbstract` subclass for the format string type.
    """
    m = FORMAT_PATTERN.fullmatch(format_string)
    if m is None:
        raise FormatParsingError(f"Format-string '{format_string}' not valid.")
    params = m.groupdict()

    kind = params["type"]

    # fill boolean parameters
    params["alternate"] = params["alternate"] == "#"
    params["zero"] = params["zero"] == "0"

    # special case
    if params["zero"] and kind in "dfeE":
        if params["fill"] is None:
            params["fill"] = "0"
        if params["align"] is None:
            params["align"] = "="

    if kind == "s" and params["precision"]:
        raise FormatError("Precision parameter is not supported for 's' format.")

    # defaults values for unset remaining parameters
    defaults = {"align": "<", "fill": " "}
    if kind in "dfeE":
        defaults |= {
            "align": ">",
            "sign": "-",
            "width": "0",
            "precision": ".6",
            "grouping": "",
        }

    for k, v in defaults.items():
        if params[k] is None:
            params[k] = v

    if kind in "dfeE":
        # convert to correct kind
        params["width"] = int(params["width"])
        params["precision"] = int(params["precision"].removeprefix("."))

    if kind not in FORMAT_CLASSES:
        raise InvalidFormatTypeError(
            f"Invalid format kind '{kind}', "
            f"expected one of '{list(FORMAT_CLASSES.keys())}'."
        )
    return FORMAT_CLASSES[kind](format_string, params)
