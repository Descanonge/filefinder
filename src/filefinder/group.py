"""Group management."""

from __future__ import annotations

import datetime as dt
import logging
import re
from collections.abc import Mapping, Sequence
from typing import Any, ClassVar, Literal, Self

from .date_elements import DATE_ELEMENTS, DateElement
from .format import Format, FormatAbstract

logger = logging.getLogger(__name__)


GroupKey = int | str
"""Type to use to select one or more groups in a pattern."""


class GroupParseError(Exception):
    """Custom errors when parsing group definition."""


class GroupSpecs:
    """Parse and validate definition."""

    KEYVALS: ClassVar[list[str]] = ["fmt", "bool", "enum", "rgx", "pre", "post"]
    """Specs in the group definition that correspond to key-values."""
    FLAGS: ClassVar[list[str]] = ["opt"]
    """Specs in the group definition that correspond to flags."""
    DEF_PATTERN: ClassVar[re.Pattern] = re.compile(
        "(?P<name>[^:]+)(?:"
        "(?P<fmt>:fmt.*?)"
        "|(?P<bool>:bool=.*?(?::.*?)??)"
        "|(?P<enum>:enum=.*?)"
        "|(?P<rgx>:rgx=.*?)"
        "|(?P<pre>:pre=.*?)"
        "|(?P<post>:post=.*?)"
        "|(?P<opt>:opt)"
        "){,6}"
    )
    """Regex pattern to find definition specs."""

    def __init__(
        self,
        name: str,
        *,
        definition: str = "",
        fmt: str | None = None,
        bool: Mapping[bool, str] | None = None,  # noqa: A002
        enum: Sequence[str] | None = None,
        rgx: str | None = None,
        pre: str | None = None,
        post: str | None = None,
        opt: bool = False,
    ) -> None:
        self.definition = definition
        self.name = name
        self.fmt = fmt
        self.bool = None if bool is None else dict(bool)
        self.enum = None if enum is None else list(enum)
        self.rgx = rgx
        self.pre = pre
        self.post = post
        self.opt = opt

        self.date_name: str | None = None
        self.date_element: DateElement | None = None
        self.name_to_date_element()

    def __repr__(self) -> str:
        out = {}
        for attr in ["name", *self.KEYVALS, *self.FLAGS]:
            value = getattr(self, attr)
            if value is not None:
                out[attr] = value
        return repr(out)

    @classmethod
    def from_string(cls, definition: str) -> Self:
        """Parse group definition to retrieve name and specs."""
        m = cls.DEF_PATTERN.fullmatch(definition)
        if m is None:
            raise GroupParseError(
                f"Could not parse the group definition '{definition}'."
            )
        specs = m.groupdict()

        # Groups in the regex only store the last match found, to check for duplicates
        # we see if current specs account for the whole definition string
        if len(definition) != len(
            "".join([s for s in specs.values() if s is not None])
        ):
            raise GroupParseError(
                f"Duplicate spec detected in group definition '{definition}'."
            )

        for key in cls.KEYVALS:
            if (value := specs.get(key)) is not None:
                specs[key] = value.removeprefix(f":{key}=")
                if not specs[key]:
                    raise GroupParseError(f"Empty specs {key} in '{definition}'.")
        for key in cls.FLAGS:
            specs[key] = specs[key] is not None

        if specs["bool"] is not None:
            options = specs["bool"].split(":", maxsplit=1)
            specs["bool"] = {
                True: options[0],
                False: options[1] if len(options) > 1 else "",
            }

        if specs["enum"] is not None:
            specs["enum"] = specs["enum"].split("|")

        specs_obj = cls(**specs, definition=definition)  # pyrefly: ignore[bad-argument-type]
        logger.debug("Parsed group definition %s to specs %s.", definition, specs_obj)
        return specs_obj

    def name_to_date_element(self) -> None:
        """Find date name and date element from group name.

        Set attributes from either a name of the form `<date_name>__<date_element>` or
        if the name is a registered date element.
        """
        if "__" in self.name:
            parts = self.name.split("__")
            if len(parts) != 2 or not parts[0]:
                raise GroupParseError(
                    f"Invalid group name '{self.name}'. "
                    f"Use format '<date name>__<date element>' ({self.definition}).",
                )
            self.date_name, date_element = parts
            if date_element not in DATE_ELEMENTS:
                raise GroupParseError(
                    f"'{self.date_element}' is not a registered date element "
                    f"({self.definition})."
                )
            self.date_element = DATE_ELEMENTS[date_element]
        elif self.name in DATE_ELEMENTS:
            self.date_name = "date"
            self.date_element = DATE_ELEMENTS[self.name]

    def create_group(self) -> Group:
        """Create corresponding group object.

        Dispatch to correct Group subclass.
        """
        if not self.name:
            raise GroupParseError(f"Group name cannot be empty ({self.definition}).")

        if self.fmt is not None and not self.fmt:
            raise GroupParseError(f"Format string cannot be empty ({self.definition}).")

        if self.date_element is not None:
            return DateGroup.from_specs(self)

        if self.bool is not None:
            return BoolGroup.from_specs(self)

        if self.enum is not None:
            return EnumGroup.from_specs(self)

        return FormatGroup.from_specs(self)


class Group:
    """Manage a group inside the filename pattern.

    Parameters
    ----------
    name
        Group name.
    rgx
        Regex. Will override any default regex or regex created from ``fmt``.
    fmt
        Format string. Will be used to format numeric values, and to create a regex
        matching that format.
    optional
        Group is optional. If True, this marks the group regex as optional (equivalent
        to appending ``?``), the group can be fixed with None (meaning the group
        does *not* appear), and it does not need to be fixed when generating filenames.
    prefix
        Group prefix. Added to fixes and regex.
    suffix
        Group suffix. Added to fixes and regex.
    definition
        The string that created the group ``%(definition)``.
    """

    def __init__(
        self,
        name: str,
        *,
        rgx: str | None = None,
        prefix: str | None = None,
        suffix: str | None = None,
        optional: bool = False,
        definition: str = "",
    ) -> None:
        self.definition: str = definition
        """The string that created the group ``%(definition)``."""
        self.name: str = name
        """Group name."""
        self.optional: bool = optional
        """Group is optional."""

        self._fix: (
            tuple[Literal["value", "regex", "list_value", "list_regex"], Any] | None
        ) = None
        """Fixed value. Can be any fixable value, None, or a sequence."""

        self.prefix: str = prefix if prefix is not None else ""
        """Group prefix. Added to fixes and regex."""
        self.suffix: str = suffix if suffix is not None else ""
        """Group suffix. Added to fixes and regex."""

        if not rgx:
            raise GroupParseError(
                "No regex has been produced. Group definition is missing properties "
                f"({self.definition})."
            )
        self.regex: str = rgx
        """Regex."""

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}[{self.name}]"

    @classmethod
    def from_specs(cls, specs: GroupSpecs) -> Self:
        """Create Group object from specs object. Check conflicts."""
        raise NotImplementedError

    @classmethod
    def from_string(cls, definition: str) -> Group:
        """Create Group object (or subclass) from string definition."""
        return GroupSpecs.from_string(definition).create_group()

    @property
    def fixed(self) -> bool:
        """True if the group has fixed value(s)."""
        return self._fix is not None

    def format(self, value: Any) -> str:
        """Return formatted string from value.

        Does not add prefix or suffix.
        """
        raise NotImplementedError

    def parse(self, string: str) -> Any:
        """Parse value from string.

        Raises
        ------
        ValueError
            Parsing has failed (should not be any other type of exception).
        """
        return self._parse(self.remove_presuffix(string))

    def _parse(self, string: str) -> Any:
        raise NotImplementedError

    def add_presuffix(self, string: str, *, escape: bool = False) -> str:
        """Add prefix and suffix to string.

        Parameters
        ----------
        string
            String to surround with prefix and suffix.
        escape
            If true, escape prefix and suffix for use in regular expression. `string` is
            not modified.
        """
        prefix, suffix = self.prefix, self.suffix
        if escape:
            prefix, suffix = re.escape(prefix), re.escape(suffix)
        return f"{prefix}{string}{suffix}"

    def remove_presuffix(self, string: str) -> str:
        """Remove prefix and suffix from string."""
        if self.prefix:
            string = string.removeprefix(self.prefix)
        if self.suffix:
            string = string.removesuffix(self.suffix)
        return string

    def prepare_fix(self, fix: Any | None) -> Any | None:
        """Prepare fix value.

        This method allows to check and change the fix value. If not overwritten in
        subclass does nothing.
        """
        return fix

    def fix(self, fix: Any | Sequence[Any], *, regex: bool = False) -> None:
        """Fix the group regex to a specific value.

        Parameters
        ----------
        fix
            A value or list of value.
        regex
            If True, the fix is a regular expression to use as-is.
        """
        is_solo = isinstance(fix, str) or not isinstance(fix, Sequence)
        if is_solo:
            fix = [fix]

        if len(fix) == 0:
            raise ValueError("A list of fixes must contain at least one element.")

        results: list[Any | None] = []
        for value in fix:
            if value is None and not self.optional:
                raise TypeError("Can only fix with None for optional groups.")
            if regex:
                if not isinstance(value, str):
                    raise TypeError(
                        "Fix value must be a string when using regex=True, "
                        f"received {type(fix)}."
                    )
                results.append(value)
            else:
                results.append(self.prepare_fix(value))

        kind = ("" if is_solo else "list_") + ("regex" if regex else "value")
        self._fix = (kind, results[0] if is_solo else results)  # pyrefly: ignore[bad-assignment]

    def unfix(self) -> None:
        """Unfix value."""
        self._fix = None

    def get_regex(self) -> str:
        """Get group regex.

        Returns the fixed value if previously specified.
        Insert the regex into a capturing group, and make it optional if
        the ``:opt`` was indicated
        """
        has_any_none = False
        has_all_none = False
        is_regex_fix = False
        if self._fix is not None:
            kind, values = self._fix
            if not kind.startswith("list_"):
                values = [values]
            if kind.endswith("value"):
                has_any_none = any(v is None for v in values)
                has_all_none = all(v is None for v in values)
                values = [re.escape(self.format(v)) for v in values if v is not None]
            else:
                is_regex_fix = True

            if has_all_none:
                # Fixed with None -> cut short, no prefix or suffix
                return "()"

            regex = "|".join(values)
        else:
            regex = self.regex

        if not is_regex_fix and (self.prefix or self.suffix):
            # we always add a non-matching group, not always necessary but this is user
            # supplied, no way of knowing when to simplify
            regex = self.add_presuffix(f"(?:{regex})", escape=True)

        # Make it matching
        regex = f"({regex})"

        if self.optional and (
            not self.fixed
            or (self.fixed and (not is_regex_fix and has_any_none and not has_all_none))
        ):
            regex = f"{regex}?"

        return regex


class FormatGroup(Group):
    """Group that uses a format string.

    Specific syntax: ``fmt=<format string>``. If neither ``fmt`` nor ``rgx`` are passed,
    will default to a ``s`` format with regular expression ``.*?`` (equivalent to a
    ``*`` glob wildcard).

    Parameters
    ----------
    fmt
        Format string following Python :ref:`formatspec`.
    rgx
        Custom regular expression that takes precedence over the one generated from
        ``fmt``.
    kwargs
        Passed to :class:`Group`.
    """

    def __init__(
        self,
        name: str,
        *,
        fmt: str | FormatAbstract | None = None,
        rgx: str | None = None,
        **kwargs: Any,
    ) -> None:
        if fmt is None:
            fmt = "s"
            if rgx is None:
                rgx = ".*?"

        if isinstance(fmt, str):
            fmt = Format(fmt)
            if not rgx:
                rgx = fmt.get_regex()

        self.format_obj: FormatAbstract = fmt
        """Format string object."""

        super().__init__(name, rgx=rgx, **kwargs)

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}[{self.name}:{self.format_obj.format_string}]"

    @classmethod
    def from_specs(cls, specs: GroupSpecs) -> Self:
        """Create Group object from specs object. Check conflicts."""
        return cls(
            specs.name,
            rgx=specs.rgx,
            fmt=specs.fmt,
            prefix=specs.pre,
            suffix=specs.post,
            optional=specs.opt,
            definition=specs.definition,
        )

    def format(self, value: Any) -> str:
        """Return formatted string from value.

        Does not add prefix or suffix. Will raise for datetime objects, otherwise they
        may silently fail the format.
        """
        if isinstance(value, dt.date | dt.datetime):
            raise TypeError(f"Cannot fix format group with a {type(value)}.")
        return self.format_obj.format(value)

    def _parse(self, string: str) -> Any:
        return self.format_obj.parse(string)


class DateGroup(FormatGroup):
    """Group corresponding to a date element.

    Specific syntax is all in the name, either:
    - name of the form ``<date_name>__<date_element>``,
    - a registered date element.

    See :doc:`/handling_dates`.

    As for other groups, if a format ``fmt`` is given it will be used to generate a
    regex, unless a regex ``rgx`` is given. Otherwise, the corresponding
    :class:`.DateElement` object will dictate the default format and regex.

    Parameters
    ----------
    date_name
        Date groups with the same date name can be managed as a date pseudo-group.
    date_element
        Object indicating what element (Y, m, d, ...) the group corresponds to.
    """

    def __init__(
        self,
        name: str,
        *,
        definition: str = "",
        date_name: str,
        date_element: DateElement,
        rgx: str | None = None,
        fmt: str | None = None,
        prefix: str | None = None,
        suffix: str | None = None,
        optional: bool = False,
    ) -> None:
        self.date_name: str = date_name
        """Name of the parent date pseudo-group."""
        self.date_element: DateElement = date_element
        """Object representing the date element (Y, m, d, ...)."""

        if not rgx:
            rgx = Format(fmt).get_regex() if fmt else self.date_element.regex
        if not fmt:
            fmt = self.date_element.fmt

        super().__init__(
            name,
            rgx=rgx,
            fmt=fmt,
            prefix=prefix,
            suffix=suffix,
            optional=optional,
            definition=definition,
        )

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}[{self.date_name}:{self.name}]"

    @classmethod
    def from_specs(cls, specs: GroupSpecs) -> Self:
        """Create Group object from specs object. Check conflicts."""
        for attr in ("enum", "bool"):
            if getattr(specs, attr) is not None:
                raise GroupParseError(
                    f"Cannot specify `{attr}` for a date group ({specs.definition})."
                )

        if not specs.date_name:
            raise GroupParseError(
                f"Date name cannot be empty for a date group({specs.definition})."
            )
        if specs.date_element is None:
            raise GroupParseError(
                f"Date element cannot be None for a date group ({specs.definition})."
            )

        return cls(
            specs.name,
            date_name=specs.date_name,
            date_element=specs.date_element,
            rgx=specs.rgx,
            fmt=specs.fmt,
            prefix=specs.pre,
            suffix=specs.post,
            optional=specs.opt,
            definition=specs.definition,
        )

    def prepare_fix(self, fix: Any) -> Any:
        """Prepare fix value. Extract element from datetime objects."""
        if isinstance(fix, dt.date | dt.datetime):
            return self.date_element.datetime_to_value(fix)

        return super().prepare_fix(fix)

    def format(self, value: Any) -> str:
        """Return formatted string from value.

        Does not add prefix or suffix. Will extract element from datetime object.
        """
        if isinstance(value, dt.date | dt.datetime):
            value = self.date_element.datetime_to_value(value)

        return super().format(value)


class BoolGroup(Group):
    """Group selecting between two strings.

    Syntax is ``bool:<true>[:<false>]``. False option may be omitted if empty.
    The format ``fmt`` cannot be user-specified.

    Parameters
    ----------
    options
        A mapping giving the two options. The False option can be omitted (then
        automatically set to the empty string).
    """

    def __init__(
        self,
        name: str,
        *,
        definition: str = "",
        options: dict[bool, str],
        rgx: str | None = None,
        prefix: str | None = None,
        suffix: str | None = None,
        optional: bool = False,
    ) -> None:
        options.setdefault(False, "")
        if set(options.keys()) != {False, True}:
            raise GroupParseError(
                "Invalid bool spec mapping, it should contain boolean keys, with "
                f"at least True defined ({options}, {definition}).",
            )

        self.options: dict[bool, str] = options
        """Dict of the two boolean possibilities."""

        if not rgx:
            rgx = "|".join(re.escape(s) for s in options.values())

        super().__init__(
            name=name,
            rgx=rgx,
            prefix=prefix,
            suffix=suffix,
            optional=optional,
            definition=definition,
        )

    def __repr__(self) -> str:
        options = "|".join(self.options.values())
        return f"{self.__class__.__name__}[{self.name}:{options}]"

    @classmethod
    def from_specs(cls, specs: GroupSpecs) -> Self:
        """Create Group object from specs object. Check conflicts."""
        for attr in ("fmt", "enum"):
            if getattr(specs, attr) is not None:
                raise GroupParseError(
                    f"Cannot specify `{attr}` for a boolean group ({specs.definition})."
                )

        if specs.bool is None:
            raise GroupParseError(
                f"`bool` cannot be None for a boolean group ({specs.definition})"
            )

        return cls(
            specs.name,
            options=specs.bool,
            rgx=specs.rgx,
            prefix=specs.pre,
            suffix=specs.post,
            optional=specs.opt,
            definition=specs.definition,
        )

    def prepare_fix(self, fix: Any | None) -> bool | None:
        """Prepare fix value. Check value is bool."""
        if fix is not None and not isinstance(fix, bool):
            raise TypeError(
                f"Bool groups can only be fixed with bool value (received {type(fix)})."
            )
        return fix

    def format(self, value: bool) -> str:  # noqa: FBT001
        """Return formatted string from value.

        Does not add prefix or suffix.
        """
        if isinstance(value, bool):
            return self.options[value]
        raise TypeError(
            f"Bool groups can only format bool values (received {type(value)})."
        )

    def _parse(self, string: str) -> Any:
        for k, v in self.options.items():
            if string == v:
                return k
        raise ValueError(
            f"Cannot parse '{string}' into boolean from options {self.options}"
        )


class EnumGroup(Group):
    """Group whose value must be from a fixed set.

    Syntax is ``enum:<A>|<B>|...``.
    The format ``fmt`` cannot be specified.

    Parameters
    ----------
    enum
        List of allowed strings.
    """

    def __init__(
        self, name: str, *, enum: Sequence[str], rgx: str | None = None, **kwargs: Any
    ) -> None:
        self.enum: list[str] = list(enum)
        """List of allowed strings."""

        if not rgx:
            rgx = "|".join(re.escape(s) for s in enum)

        super().__init__(name, rgx=rgx, **kwargs)

    def __repr__(self) -> str:
        enum = "|".join(self.enum)
        return f"{self.__class__.__name__}[{self.name}:{enum}]"

    @classmethod
    def from_specs(cls, specs: GroupSpecs) -> Self:
        """Create Group object from specs object. Check conflicts."""
        for attr in ("fmt", "bool"):
            if getattr(specs, attr) is not None:
                raise GroupParseError(
                    f"Cannot specify `{attr}` for an enum group ({specs.definition})."
                )

        if specs.enum is None:
            raise GroupParseError(
                f"`set` cannot be empty for an enum group ({specs.definition})."
            )

        return cls(
            specs.name,
            rgx=specs.rgx,
            enum=specs.enum,
            prefix=specs.pre,
            suffix=specs.post,
            optional=specs.opt,
            definition=specs.definition,
        )

    def _parse(self, string: str) -> Any:
        if string in self.enum:
            return string
        raise ValueError(f"Value '{string}' is not in enumeration {self.enum}.")

    def format(self, value: str) -> str:
        """Return formatted string from value.

        Does not add prefix or suffix.
        """
        if not isinstance(value, str):
            raise TypeError(
                f"Enum groups can only format str, received({type(value)})."
            )
        return value

    def prepare_fix(self, fix: Any | None) -> str | None:
        """Prepare fix value. Check value is a string in the enumeration."""
        if fix is None:
            return fix
        if not isinstance(fix, str):
            raise TypeError(
                f"Fix value must be a str for enum groups (received {type(fix)})"
            )
        if fix not in self.enum:
            raise KeyError(f"Fix value '{fix}' is not in enumeration {self.enum}")
        return fix


class GroupList:
    """Container for groups."""

    groups: list[Group]
    """List of groups. Must be created by subclasses."""

    def get_groups_indices(self, key: GroupKey) -> list[int]:
        """Get sorted list of groups indices corresponding to key.

        Parameters
        ----------
        key
            Can be an integer index, or a string of a group name. Since multiple groups
            can share the same name, multiple indices can be returned (sorted).

        Raises
        ------
        IndexError
            No group corresponding to the key
        TypeError
            Key is not int or str
        """
        if isinstance(key, int):
            if key < 0 or key >= len(self.groups):
                raise IndexError(
                    f"Group index {key} out of range ({len(self.groups)} groups)"
                )
            return [key]
        if isinstance(key, str):
            selected = [
                i
                for i, group in enumerate(self.groups)
                if key == group.name
                or (isinstance(group, DateGroup) and key == group.date_name)
            ]

            if len(selected) == 0:
                raise IndexError(f"No group found for key '{key}'")
            return selected
        raise TypeError("Key must be int or str.")

    def get_groups(self, key: GroupKey) -> list[Group]:
        """Return list of groups corresponding to key.

        Parameters
        ----------
        key
            Can be group index or name.

        Raises
        ------
        IndexError
            No group found for key (out of range or unknown name).
        TypeError
            Key type is not valid.
        """
        selected = self.get_groups_indices(key)
        return [self.groups[i] for i in selected]

    def get_group_names(self, *, fixed: bool | None = None) -> set[str]:
        """Get the names of groups in the pattern.

        Parameters
        ----------
        fixed
            If True, only return names of groups with a fixed value. If False, return
            only those without a fixed value. If None (default), return names of all
            groups.
        """
        groups = self.groups
        if fixed is not None:
            groups = [g for g in groups if g.fixed == fixed]

        return {g.name for g in groups}

    def get_date_names(self) -> set[str]:
        """Get the names of date pseudo-groups in the pattern.

        Examples
        --------
        ::

            "%(start:Y)%(start:j)_%(end:Y)%(end:j)" -> {"start", "end"}
            "%(Y)-%(m)-%(d)" -> {"date"}
        """
        return {g.date_name for g in self.groups if isinstance(g, DateGroup)}


def make_date_groups(date_format: str, name: str = "") -> str:
    """Create a pattern string for multiple dates groups.

    Parameters
    ----------
    date_format
        A date format as given to strftime, with each group marked with a percent sign
        followed a default element ('%Y' for instance).
    name
        Name of all the date groups. Can be left empty.

    Example
    -------
    >>> make_date_groups("%Y%m%d", name="start")
    "%(start__Y)%(start__m)%(start__d)"
    >>> make_date_groups("%Y-%m-%d %H:%M:%S")
    "%(Y)%(m)%(d) %(H):%(M):%(S)"
    """

    def replace(match: re.Match) -> str:
        spec = match.group(1)
        if name:
            spec += f":date={name}"
        return f"%({spec})"

    rgx = "|".join(DATE_ELEMENTS.keys())
    return re.sub(f"%({rgx})", replace, date_format)
