"""Group management."""

from __future__ import annotations

import datetime as dt
import logging
import re
from collections.abc import Mapping, Sequence
from typing import Any, ClassVar, Self

from .date_elements import DateElement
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
        for attr in [
            "name",
            "fmt",
            "bool",
            "enum",
            "rgx",
            "pre",
            "post",
            "opt",
            "date_name",
            "date_element",
        ]:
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
            if date_element not in DateElement.registered():
                raise GroupParseError(
                    f"'{self.date_element}' is not a registered date element "
                    f"({self.definition})."
                )
            self.date_element = DateElement.get(date_element)
        elif self.name in DateElement.registered():
            self.date_name = "date"
            self.date_element = DateElement.get(self.name)

    def create_group(self) -> Group:
        """Create corresponding group object.

        Disptach to correct Group subclass.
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
    name:
        Group name.
    rgx:
        Regex. Will override any default regex or regex created from ``fmt``.
    fmt:
        Format string. Will be used to format numeric values, and to create a regex
        matching that format.
    optional:
        Group is optional. If True, this marks the group regex as optional (equivalent
        to appending ``?``), the group can be fixed with None (meaning the group
        does *not* appear), and it does not need to be fixed when generating filenames.
    prefix:
        Group prefix. Added to fixes and regex.
    suffix:
        Group suffix. Added to fixes and regex.
    definition:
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

        self._fixed = False
        self.fixed_value: Any | list[Any] | None = None
        """Current fixed value(s). None if not fixed."""
        self.fixed_string: str | list[str] | None = None
        """String representation(s) of current fixed value(s). None if not fixed."""
        self.fixed_regex: str | None = None
        """Regex to match current fixed value(s). None if not fixed."""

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
        """Human readable information."""
        return "\n".join([super().__repr__(), self.__str__()])

    def __str__(self) -> str:
        """Human readable information."""
        return self.name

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
        return self._fixed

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
        escape:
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

    def get_single_fix_result(
        self, fix: Any, *, regex: bool = False
    ) -> tuple[Any, str, str]:
        """Return the fixed value, fixed string, and regex for a single fix.

        Parameters
        ----------
        fix:
            String or value to fix:
        TODO: doc

        Returns
        -------
        fixed_value: Any
            The fixed value. If the input fix is a date, the appropriate element is
            isolated.
        fixed_string: str
            The formatted fix, to use in filename creation.
        fixed_regex: str
            The resulting regex, to use in creating the Finder regex.
        """
        if regex:
            if not isinstance(fix, str):
                raise TypeError(
                    "Fix value must be a string when using regex=True, "
                    f"received {type(fix)}."
                )
            return fix, fix, fix

        if fix is None:
            if not self.optional:
                raise TypeError("Can only fix with None for optional groups.")
            return None, "", ""

        fix, fixed_string = self._get_single_fix_result(fix)
        return fix, self.add_presuffix(fixed_string), re.escape(fixed_string)

    def _get_single_fix_result(self, fix: Any) -> tuple[Any, str]:
        raise NotImplementedError

    def get_fix_result(
        self, fix: Any | Sequence[Any], *, regex: bool = False
    ) -> tuple[Any, str, str] | tuple[list[Any], list[str], str]:
        """Return the fixed value, fixed string, and regex for one or more fix.

        Parameters
        ----------
        fix:
            String or value to fix, or a sequence thereof.

        Returns
        -------
        fixed_value:
            The fixed value(s). If the input fix is a date, this contains only the
            appropriate element.
        fixed_string:
            The formatted fix(es), to use in filename creation.
        fixed_regex:
            The regex, to use in creating the Finder regex. If there are multiple fix
            values, the regex is an OR pattern (without parentheses).
        """
        is_solo = isinstance(fix, str) or not isinstance(fix, Sequence)
        if is_solo:
            fix = [fix]

        if len(fix) == 0:
            raise ValueError("A list of fixes must contain at least one element.")

        results = [self.get_single_fix_result(f, regex=regex) for f in fix]
        values, strings, regexes = [list(i) for i in zip(*results, strict=True)]

        if is_solo:
            return values[0], strings[0], regexes[0]
        return values, strings, "|".join(regexes)

    def fix(self, fix: Any | Sequence[Any], *, regex: bool = False) -> None:
        """Fix the group regex to a specific value.

        Parameters
        ----------
        fix:
            A string is directly used as a regular expression, otherwise the
            value is formatted according to the group specifications.
        """
        values, strings, fixed_regex = self.get_fix_result(fix, regex=regex)

        self._fixed = True
        self.fixed_value = values
        self.fixed_string = strings
        self.fixed_regex = fixed_regex

    def unfix(self) -> None:
        """Unfix value."""
        self._fixed = False
        self.fixed_value = None
        self.fixed_string = None
        self.fixed_regex = None

    def get_regex(self) -> str:
        """Get group regex.

        Returns the fixed value if previously specified.
        Insert the regex into a capturing group, and make it optional if
        the ``:opt`` was indicated
        """
        if self.fixed_regex is not None:
            rgx = self.fixed_regex
        else:
            rgx = self.regex

        if self.prefix or self.suffix:
            rgx = self.add_presuffix(f"(?:{rgx})", escape=True)

        # Make it matching
        rgx = f"({rgx})"
        if self.optional and not self.fixed:
            rgx = f"{rgx}?"

        return rgx


class FormatGroup(Group):
    """Group that uses a format string.

    Specific synax: ``fmt=<format string>``.

    Parameters
    ----------
    fmt:
        Format string.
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

        Does not add prefix or suffix.
        """
        return self.format_obj.format(value)

    def _parse(self, string: str) -> Any:
        return self.format_obj.parse(string)

    def _get_single_fix_result(self, fix: Any) -> tuple[Any, str]:
        # raise against datetime because they silently fail otherwise
        if isinstance(fix, dt.date | dt.datetime):
            raise TypeError(f"Cannot fix format group with a {type(fix)}.")
        return fix, self.format_obj.format(fix)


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
    date_name:
        Date groups with the same date name can be managed as a date pseudo-group.
    date_element:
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

    def _get_single_fix_result(self, fix: Any) -> tuple[Any, str]:
        if isinstance(fix, dt.date | dt.datetime):
            fixed_value = self.date_element.datetime_to_value(fix)
            return fixed_value, self.format_obj.format(fixed_value)

        return super()._get_single_fix_result(fix)


class BoolGroup(Group):
    """Group selecting between two strings.

    Syntax is ``bool:<true>[:<false>]``. False option may be omitted if empty.
    The format ``fmt`` cannot be user-specified.

    Parameters
    ----------
    options:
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

    def _get_single_fix_result(self, fix: Any) -> tuple[Any, str]:
        if isinstance(fix, bool):
            return fix, self.options[fix]
        raise TypeError(
            f"Bool groups can only be fixed with bool value (received {type(fix)})."
        )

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

    def _get_single_fix_result(self, fix: str) -> tuple[Any, str]:
        if not isinstance(fix, str):
            raise TypeError(
                f"Fix value must be a str for enum groups (received {type(fix)})"
            )
        if fix not in self.enum:
            raise KeyError(f"Fix value '{fix}' is not in enumeration {self.enum}")
        return fix, fix


def get_groups_indices(groups: list[Group], key: GroupKey) -> list[int]:
    """Get sorted list of groups indices corresponding to key.

    Key can be an integer index, or a string of a group name. Since multiple
    groups can share the same name, multiple indices can be returned (sorted).

    Raises
    ------
    IndexError
        No group corresponding to the key
    TypeError
        Key is not int or str
    """
    if isinstance(key, int):
        if key < 0 or key >= len(groups):
            raise IndexError(f"Group index {key} out of range ({len(groups)} groups)")
        return [key]
    if isinstance(key, str):
        selected = [
            i
            for i, group in enumerate(groups)
            if key == group.name
            or (isinstance(group, DateGroup) and key == group.date_name)
        ]

        if len(selected) == 0:
            raise IndexError(f"No group found for key '{key}'")
        return selected

    raise TypeError("Key must be int or str.")


def get_date_names(groups: Sequence[Group]) -> set[str]:
    """Get the names of date pseudo-groups."""
    return {g.date_name for g in groups if isinstance(g, DateGroup)}
