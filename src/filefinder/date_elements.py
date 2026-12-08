"""Definition of available date elements.

.. note::

    These objects are just collections of methods without any state (there are only
    class attributes). This could be enforced by only using class methods, but I am
    using instances and bound methods as it is slightly more convenient. This does not
    change much as the package only accesses date elements via the registry, so
    modifiying the instance there will propagate correctly.
"""

# ruff: file-ignore[N801]

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable
from typing import Any, ClassVar, Literal

__all__ = [
    "DateElement",
    "DateElements",
    "datetime_to_str",
    "datetime_to_value",
]


class DateElements:
    """Date element registry.

    This stores instances of :class:`DateElement` subclasses.
    """

    ELEMENTS: ClassVar[dict[str, DateElement]] = {}
    """Dictionary of instances of registered element classes."""

    @classmethod
    def add(cls, key: str, date_element: DateElement) -> None:
        """Register a new element class."""
        cls.ELEMENTS[key] = date_element

    @classmethod
    def get(cls, key: str) -> DateElement:
        """Obtain a DateElement instance for the corresponding element key.

        Raises
        ------
        KeyError
            If not a registered element.
        """
        if key not in cls.ELEMENTS:
            raise KeyError(
                f"'{key}' is not a registered date element. "
                f"Should be one of {list(cls.ELEMENTS.keys())}."
            )
        return cls.ELEMENTS[key]

    @classmethod
    def registered(cls) -> list[str]:
        """List of registered element names."""
        return list(cls.ELEMENTS.keys())

    @classmethod
    def all_contains(cls, keys: Iterable[str]) -> set[str]:
        """Set of the datetime arguments that can be infered from multiple elements."""
        contains = set()
        for key in keys:
            contains |= set(cls.get(key).contains)
        return contains


class DateElement:
    """Date element base class.

    A class representing a date element that can be used in a date group, and parsed
    into a datetime object.

    Any subclass with a non-empty key attribute will be registered in
    :class:`DateElements`.
    """

    key: ClassVar[str]
    """Name of the element."""
    regex: ClassVar[str]
    """Default regular-expression."""
    fmt: ClassVar[str] = "s"
    """Default format string."""
    contains: ClassVar[tuple[str, ...]] = ()
    """What :class:`datetime.datetime` arguments can be inferred from this element."""
    parsable: ClassVar[bool] = True
    """If this element should be used for date parsing. If False, matches will be
    ignored by the parser."""
    description: ClassVar[str] = "placeholder"
    """Description used in the documentation."""

    def __init_subclass__(cls, **kwargs: Any) -> None:
        if hasattr(cls, "key") and cls.key:
            DateElements.add(cls.key, cls())

    def __repr__(self) -> str:
        return f"DateElement[{self.key}]"

    def is_time(self) -> bool:
        """If this element is associated to properties of datetime (not just date)."""
        any_time = set(self.contains) & {
            "hour",
            "minute",
            "second",
            "microsecond",
            "tzinfo",
        }
        return len(any_time) > 0

    def format(self, value: Any) -> str:
        """Format a value according to the date element format.

        This should only be used for formatting default date elements that may be passed
        by the user as unformatted values. Groups will use their own format string (that
        can be changed by the user in the group specifications).
        """
        return f"{{:{self.fmt}}}".format(value)

    def datetime_to_str(self, date: dt.datetime | dt.date) -> str:
        """Extract element from a datetime object and format it."""
        return self.format(self.datetime_to_value(date))

    def datetime_to_value(self, date: dt.datetime | dt.date) -> int | float | str:
        """Extract element from a datetime object."""
        raise NotImplementedError

    def prepare(self, s: str, **kwargs: Any) -> dict[str, str]:  # noqa: ARG002
        """Prepare element for strptime.

        By default, this returns the same element with no change.

        Parameters
        ----------
        s
            String match of date element.
        kwargs
            Currently empty. In the future, could be additional information passed by
            the parser.

        Returns
        -------
        update
            Dictionnary of elements to add or change.
        """
        return {self.key: s}


## Date attributes
class DateElementDateAttr(DateElement):
    """Element is a simple date attribute."""

    date_attr: ClassVar[Literal["year", "month", "day"]]

    def datetime_to_value(self, date: dt.datetime | dt.date) -> int:
        return getattr(date, self.date_attr)


class DateElement_Y(DateElementDateAttr):
    """Year (YYYY)."""

    key = "Y"
    regex = r"\d{4}"
    fmt = "04d"
    date_attr = "year"
    contains = ("year",)
    description = "Year (YYYY)"


class DateElement_m(DateElementDateAttr):
    """Month (mm)."""

    key = "m"
    regex = r"\d\d"
    fmt = "02d"
    date_attr = "month"
    contains = ("month",)
    description = "Month (mm)"


class DateElement_d(DateElementDateAttr):
    """Day of month (dd)."""

    key = "d"
    regex = r"\d\d"
    fmt = "02d"
    date_attr = "day"
    contains = ("day",)
    description = "Day (dd)"


## Time attributes
class DateElementTimeAttr(DateElement):
    """Element is a simple time attribute."""

    time_attr: ClassVar[Literal["hour", "minute", "second", "microsecond"]]

    def datetime_to_value(self, date: dt.datetime | dt.date) -> int:
        if not isinstance(date, dt.datetime):
            raise TypeError
        return getattr(date, self.time_attr)


class DateElement_H(DateElementTimeAttr):
    """Hour (HH)."""

    key = "H"
    regex = r"\d\d"
    fmt = "02d"
    time_attr = "hour"
    contains = ("hour",)
    description = "Hour, 24-hour clock (HH)"


class DateElement_M(DateElementTimeAttr):
    """Minute (MM)."""

    key = "M"
    regex = r"\d\d"
    fmt = "02d"
    time_attr = "minute"
    contains = ("minute",)
    description = "Minute (MM)"


class DateElement_S(DateElementTimeAttr):
    """Second (SS)."""

    key = "S"
    regex = r"\d\d"
    fmt = "02d"
    time_attr = "second"
    contains = ("second",)
    description = "Second (SS)"


class DateElement_f(DateElementTimeAttr):
    """Microsecond (ffffff)."""

    key = "f"
    regex = r"\d{6}"
    fmt = "06d"
    time_attr = "microsecond"
    contains = ("microsecond",)
    description = "Microsecond (ffffff)"


## Strings obtained from strftime
class DateElementStr(DateElement):
    """Element is a string that can directly be obtained with strftime."""

    def datetime_to_value(self, date: dt.datetime | dt.date) -> str:
        return date.strftime(f"%{self.key}")


class DateElement_a(DateElementStr):
    """Weekday name, abbreviated. Current locale."""

    key = "a"
    regex = r"\w+"
    contains = ("month", "day")
    description = "Week day name, in current locale, abbreviated"


class DateElement_A(DateElementStr):
    """Weekday name. Current locale."""

    key = "A"
    regex = r"\w+"
    contains = ("month", "day")
    description = "Week day name, in current locale"


class DateElement_b(DateElementStr):
    """Month name, abbreviated. Current locale."""

    key = "b"
    regex = r"\w+"
    contains = ("month",)
    description = "Month name, in current locale, abbreviated"


class DateElement_B(DateElementStr):
    """Month name. Current locale."""

    key = "B"
    regex = r"\w+"
    contains = ("month",)
    description = "Month name, in current locale"


## Integers obtained from strftime
class DateElementStrInt(DateElement):
    """Element is an integer that can be obtained from strftime."""

    def datetime_to_value(self, date: dt.datetime | dt.date) -> int:
        return int(date.strftime(f"%{self.key}"))


class DateElement_I(DateElementStrInt):
    """Hour, 12-hour clock (01-12)."""

    key = "I"
    regex = r"\d\d"
    fmt = "02d"
    contains = ("hour",)
    description = "Hour, 12-hour clock (01-12)"

    def datetime_to_value(self, date: dt.datetime | dt.date) -> int:
        if not isinstance(date, dt.datetime):
            raise TypeError
        return super().datetime_to_value(date)


class DateElement_j(DateElementStrInt):
    """Day of year (jjj)."""

    key = "j"
    regex = r"\d{3}"
    fmt = "03d"
    contains = ("month", "day")
    description = "Day of year (jjj)"


class DateElement_u(DateElementStrInt):
    """Weekday (1-7, Monday=1)."""

    key = "u"
    regex = r"\d"
    fmt = "01d"
    contains = ("month", "day")
    description = "Week day (1-7, Monday=1)"


class DateElement_U(DateElementStrInt):
    """Week number, starting from first Sunday."""

    key = "U"
    regex = r"\d\d"
    fmt = "02d"
    contains = ("month", "day")
    description = "Week number (00-53, week 1 starts at first Sunday)"


class DateElement_w(DateElementStrInt):
    """Weekday (0-6, Sunday=0)."""

    key = "w"
    regex = r"\d"
    fmt = "01d"
    contains = ("month", "day")
    description = "Week day (1-7, Sunday=0)"


class DateElement_W(DateElementStrInt):
    """Week number, starting from first Monday."""

    key = "W"
    regex = r"\d\d"
    fmt = "02d"
    contains = ("month", "day")
    description = "Week number (00-53, week 1 starts at first Monday)"


## Others
class DateElement_p(DateElement):
    """AM/PM (uppercase)."""

    key = "p"
    regex = r"AM|PM"
    contains = ("hour",)
    description = "AM/PM"

    def datetime_to_value(self, date: dt.datetime | dt.date) -> str:
        if not isinstance(date, dt.datetime):
            raise TypeError
        return "AM" if date.hour < 12 else "PM"


class DateElement_P(DateElement):
    """am/pm (lowercase)."""

    key = "P"
    regex = r"am|pm"
    contains = ("hour",)
    description = "am/pm"

    def datetime_to_value(self, date: dt.datetime | dt.date) -> str:
        if not isinstance(date, dt.datetime):
            raise TypeError
        return "am" if date.hour < 12 else "pm"

    def prepare(self, s: str, **kwargs: Any) -> dict[str, str]:  # noqa: ARG002
        return {"p": s.upper()}


class DateElement_s(DateElement):
    """Timestamp (seconds since epoch)."""

    key = "s"
    regex = r"[+-]?\d+(?:\.\d{6})?"
    fmt = ".6f"
    contains = ("year", "month", "day", "hour", "minute", "second", "microsecond")
    description = "Timestamp, seconds since epoch (1970-01-01 00:00:00 UTC)"

    def datetime_to_value(self, date: dt.datetime | dt.date) -> float:
        if not isinstance(date, dt.datetime):
            raise TypeError
        if date.tzinfo is None:
            # Assume naive is UTC. timestamp will otherwise take it as local time
            date = date.replace(tzinfo=dt.UTC)
        return date.timestamp()


class DateElement_z(DateElement):
    """Timezone (±HHMM[SS[.ffffff]])."""

    key = "z"
    regex = r"[+-]\d{4}(?:\d\d(?:\.\d{6})?)?"
    contains = ("tzinfo",)
    description = "UTC offset (±HHMM[SS[.ffffff]])"

    def format(self, value: str | dt.tzinfo) -> str:
        if isinstance(value, dt.tzinfo):
            # this allows for passing a timezone object in the default date
            return self.datetime_to_value(dt.datetime(1970, 0, 0, tzinfo=value))
        return super().format(value)

    def datetime_to_value(self, date: dt.datetime | dt.date) -> str:
        if not isinstance(date, dt.datetime):
            raise TypeError
        return date.strftime("%z") if date.tzinfo is not None else "+0000"


## Composites
class DateElement_F(DateElement):
    """Date (YYYY-mm-dd). Not locale dependant."""

    key = "F"
    regex = r"\d{4}-\d\d-\d\d"
    contains = ("year", "month", "day")
    description = "Date (YYYY-mm-dd)"

    def datetime_to_value(self, date: dt.datetime | dt.date) -> str:
        return f"{date.year:04d}-{date.month:02d}-{date.day:02d}"

    def prepare(self, s: str, **kwargs: Any) -> dict[str, str]:  # noqa: ARG002
        splits = s.split("-")
        if len(splits) != 3:
            raise ValueError(f"Could not parse date '{s}' (expected YYYY-mm-dd).")

        return dict(zip(["Y", "m", "d"], splits, strict=True))


class DateElement_x(DateElement):
    """Date (YYYYmmdd). Not locale dependant."""

    key = "x"
    regex = r"\d{8}"
    contains = ("year", "month", "day")
    description = "Date (YYYYmmdd)"

    def datetime_to_value(self, date: dt.datetime | dt.date) -> str:
        return f"{date.year:04d}{date.month:02d}{date.day:02d}"

    def prepare(self, s: str, **kwargs: Any) -> dict[str, str]:  # noqa: ARG002
        if len(s) < 5:
            raise ValueError(f"Could not parse date '{s}' (expected YYYYmmdd).")
        return {"Y": s[:-4], "m": s[-4:-2], "d": s[-2:]}


class DateElement_T(DateElement):
    """Time (HHMMSS). Not locale dependant."""

    key = "T"
    regex = r"\d{6}"
    contains = ("hour", "minute", "second")
    description = "Time (HHMMSS)"

    def datetime_to_value(self, date: dt.datetime | dt.date) -> str:
        if not isinstance(date, dt.datetime):
            raise TypeError
        return f"{date.hour:02d}{date.minute:02d}{date.second:02d}"

    def prepare(self, s: str, **kwargs: Any) -> dict[str, str]:  # noqa: ARG002
        if len(s) != 6:
            raise ValueError(f"Could not parse time '{s}' (expected HHMMSS).")
        return {"H": s[:2], "M": s[2:4], "S": s[4:]}


def datetime_to_str(date: dt.datetime | dt.date, element: str) -> str:
    """Extract element from a datetime object and format it."""
    return DateElements.get(element).datetime_to_str(date)


def datetime_to_value(date: dt.datetime | dt.date, element: str) -> int | float | str:
    """Extract element from a datetime object."""
    return DateElements.get(element).datetime_to_value(date)
