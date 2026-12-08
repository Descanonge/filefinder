"""Main class."""

import datetime as dt
import itertools
import logging
import os
import re
import warnings
from collections.abc import Callable, Generator, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal, overload

from .filters import FilterByDate, FilterByGroup, FilterList
from .group import Group, GroupKey, GroupSpecs, get_date_names, get_groups_indices
from .matches import DefaultDate, FileMatch, GroupMatch

logger = logging.getLogger(__name__)


def _to_path(path: str | Path) -> Path:
    return path if isinstance(path, Path) else Path(path)


def _log_list(
    logger: logging.Logger,
    elements: Sequence[str],
    *,
    level: int = logging.DEBUG,
    max_log_lines: int = 4,
) -> None:
    """Log a list of elements. Truncate if too long."""
    if logger.isEnabledFor(level):
        is_long = len(elements) > max_log_lines
        i_max = max_log_lines - 2 if is_long else len(elements)
        for element in elements[:i_max]:
            logger.log(level, "\t%s", element)
        if is_long:
            logger.log(level, "\t...")
            logger.log(level, "\t%s", elements[-1])


def _handle_walk_error(exc: OSError) -> None:
    """Handle OS errors when scanning directories."""
    warnings.warn(str(exc), stacklevel=1)


def find(
    pattern: str,
    *,
    root: str | Path | None = None,
    relative: bool = False,
    regex_outside_groups: bool = False,
    scan_everything: bool = False,
    follow_symlinks: bool = False,
    group_delimiters: tuple[str, str, str] | None = None,
    file_type: str = "fd",
    **fixes: Any,
) -> list[Path]:
    """Find files corresponding to pattern.

    This is a functional version of :class:`Finder`.

    Parameters
    ----------
    pattern:
        The filename pattern. See :doc:`/pattern` for details.
    root:
        The root directory of the filetree where all files can be found. If not
        supplied, the current working directory will be used.
    relative:
        If True, filenames are returned relative to the root directory. If not, paths
        are absolute (default).
    regex_outside_groups:
        If True, characters outside of groups are considered as valid regex (and
        not escaped). Default is False.
    scan_everything:
        If True, look into all sub-directories up to a depth of
        :attr:`Finder.MAX_SCAN_DEPTH`. This is appropriate if the pattern contains
        optional sub-directories. If False (default), only explore sub-directories that
        match the corresponding part of the regular expression. See
        :ref:`directories-in-pattern`.
    follow_symlinks:
        If True, follow symbolic links pointing to directories when scanning for files.
    group_delimiters:
        Tuple of (prefix, start characters, end characters) that defines how groups are
        delimited in the pattern. Start and end character must be balanced within the
        group. Prefix can be empty. If None, the default ``%()`` is used.
    file_type:
        Restrict types of files scanned. All types present in this string will be
        scanned for.

        - ``"f"``: regular file
        - ``"d"``: directory

        Is automatically set to ``"d"`` (only directories) if the pattern ends in a
        folder separator.
    fixes:
        Fix to apply. See :ref:`fixing`.
    """
    finder = Finder(
        pattern,
        root=root,
        regex_outside_groups=regex_outside_groups,
        scan_everything=scan_everything,
        follow_symlinks=follow_symlinks,
        group_delimiters=group_delimiters,
        file_type=file_type,
    )
    finder.fix(**fixes)
    return finder.get_files(relative=relative)


def make_filename(
    pattern: str,
    *,
    root: str | Path | None = None,
    relative: bool = False,
    group_delimiters: tuple[str, str, str] | None = None,
    fixes_str: Mapping[GroupKey, str] | None = None,
    **fixes: Any,
) -> Path:
    """Find files corresponding to pattern.

    This is a functional version of :meth:`Finder.make_filename`.

    Parameters
    ----------
    pattern:
        The filename pattern. See :doc:`/pattern` for details.
    root:
        The root directory of the filetree where all files can be found. If not
        supplied, the current working directory will be used.
    relative:
        If True, filename is returned relative to the root directory. If not, paths are
        absolute (default).
    group_delimiters:
        Tuple of (prefix, start characters, end characters) that defines how groups are
        delimited in the pattern. Start and end character must be balanced within the
        group. Prefix can be empty. If None, the default ``%()`` is used.
    fixes_str:
        Fix to apply, as unformatted strings.
    fixes:
        Fix to apply. See :ref:`fixing`.
    """
    finder = Finder(pattern, root=root, group_delimiters=group_delimiters)
    return finder.make_filename(relative=relative, fixes_str=fixes_str, **fixes)


class Finder:
    """Find files using a filename pattern.

    Parameters
    ----------
    pattern:
        The filename pattern. See :doc:`/pattern` for details.
    root:
        The root directory of the filetree where all files can be found. If not
        supplied, the current working directory will be used.
    regex_outside_groups:
        If True, characters outside of groups are considered as valid regex (and
        not escaped). Default is False.
    scan_everything:
        If True, look into all sub-directories up to a depth of :attr:`MAX_SCAN_DEPTH`.
        This is appropriate if the pattern contains optional sub-directories. If False
        (default), only explore sub-directories that match the corresponding part of the
        regular expression. See :ref:`directories-in-pattern`.
    follow_symlinks:
        If True, follow symbolic links pointing to directories when scanning for files.
    group_delimiters:
        Tuple of (prefix, start characters, end characters) that defines how groups are
        delimited in the pattern. Start and end character must be balanced within the
        group. Prefix can be empty. If None, the default ``%()`` is used.
    file_type:
        Restrict types of files scanned. All types present in this string will be
        scanned for.

        - ``"f"``: regular file
        - ``"d"``: directory

        Is automatically set to ``"d"`` (only directories) if the pattern ends in a
        folder separator.
    """

    MAX_SCAN_DEPTH: int = 32
    """Maximum sub-directory depth to scan when :attr:`scan_everything` is True."""

    def __init__(
        self,
        pattern: str,
        *,
        root: str | Path | None = None,
        regex_outside_groups: bool = False,
        scan_everything: bool = False,
        follow_symlinks: bool = False,
        group_delimiters: tuple[str, str, str] | None = None,
        file_type: str = "fd",
    ) -> None:
        if root is None:
            root = Path.cwd()
        self.root: Path = _to_path(root).expanduser()
        """The root directory containing files."""

        self._regex_outside_groups: bool = regex_outside_groups
        self._scan_everything: bool = scan_everything
        self._follow_symlinks: bool = follow_symlinks
        self._file_type: str = file_type
        if group_delimiters is None:
            group_delimiters = ("%", "(", ")")
        self._group_delimiters: tuple[str, str, str] = group_delimiters

        self.groups: list[Group] = []
        """Group objects, in the order they appear in the pattern."""
        self.segments: list[str] = []
        """Segments of the pattern. Used to replace specific groups.
        `['text before group 1', 'group 1',
        'text before group 2, 'group 2', ..., 'last group', 'text after last group']`
        """

        self._matches: list[FileMatch] = []
        self.scanned: bool = False
        """True if files have been scanned with current parameters."""

        self.filters: FilterList = FilterList()
        """List of filters to apply to found files."""

        self._pattern: str = ""
        self.set_pattern(pattern)

    @property
    def pattern(self) -> str:
        """Filename pattern.

        .. note::

            This property can be set. If the given value is different from the current
            one, the cache will be cleared, group objects re-created, all filters
            removed.
        """
        return self._pattern

    @pattern.setter
    def pattern(self, pattern: str) -> None:
        if pattern != self._pattern:
            self.set_pattern(pattern)

    @property
    def regex_outside_groups(self) -> bool:
        """If True, characters outside of groups are considered as valid regex.

        .. note::

            This property can be set. If the given value is different from the current
            one, the cache will be cleared.
        """
        return self._regex_outside_groups

    @regex_outside_groups.setter
    def regex_outside_groups(self, regex_outside_groups: bool) -> None:
        if regex_outside_groups != self._regex_outside_groups:
            self._regex_outside_groups = regex_outside_groups
            self.clear_cache()

    @property
    def scan_everything(self) -> bool:
        """Whether to scan all subdirectories or filter them using the pattern.

        See :ref:`directories-in-pattern` for details.

        .. note::

            This property can be set. If the given value is different from the current
            one, the cache will be cleared.
        """
        return self._scan_everything

    @scan_everything.setter
    def scan_everything(self, scan_everything: bool) -> None:
        if scan_everything != self._scan_everything:
            self._scan_everything = scan_everything
            self.clear_cache()

    @property
    def follow_symlinks(self) -> bool:
        """Whether to follow symbolic links to directories when scanning files.

        .. note::

            This property can be set. If the given value is different from the current
            one, the cache will be cleared.
        """
        return self._follow_symlinks

    @follow_symlinks.setter
    def follow_symlinks(self, follow_symlinks: bool) -> None:
        if follow_symlinks != self._follow_symlinks:
            self._follow_symlinks = follow_symlinks
            self.clear_cache()

    @property
    def file_type(self) -> str:
        """What types of files will be scanned.

        Each type correspond to a character. Every file type present will be scanned for.

        - ``"f"``: regular files
        - ``"d"``: directory

        .. note::

            This property can be set. If the given value is different from the current
            one, the cache will be cleared.
        """
        return self._file_type

    @file_type.setter
    def file_type(self, file_type: str) -> None:
        if set(file_type) != set(self._file_type):
            self._file_type = file_type
            self.clear_cache()

    @property
    def group_delimiters(self) -> tuple[str, str, str]:
        """Tuple of (prefix, start characters, end characters).

        Defines how groups are delimited in the pattern. Start and end character must be
        balanced within the group. Prefix can be empty.

        .. note::

            This property can be set. If the given value is different from the current
            one, the cache will be cleared, group objects re-created, all filters
            removed.
        """
        return self._group_delimiters

    @group_delimiters.setter
    def group_delimiters(self, group_delimiters: tuple[str, str, str]) -> None:
        if len(group_delimiters) != 3:
            raise IndexError(
                "Group delimiters must be a tuple of (prefix, start characters, "
                f"end characters), received '{group_delimiters}'."
            )
        group_delimiters = tuple(group_delimiters)
        if self._group_delimiters != group_delimiters:
            self._group_delimiters = group_delimiters
            self.set_pattern(self._pattern)

    @property
    def n_groups(self) -> int:
        """Number of groups in the pattern."""
        return len(self.groups)

    @property
    def matches(self) -> list[FileMatch]:
        """List of matches objects.

        Lazily scan files: if files were already scanned, just return
        the stored list of matches.
        """
        if not self.scanned:
            self.find_files()
        return self._matches

    @property
    def files(self) -> list[Path]:
        """List of filenames scanned (absolute paths).

        Lazily scan files: if files were already scanned, just return
        the stored list of filenames.
        """
        if not self.scanned:
            self.find_files()
        return self.get_files()

    def __repr__(self) -> str:
        """Human readable information (long)."""
        s = [
            self.__class__.__qualname__,
            f"root: {self.root}",
            f"pattern: {self._pattern}",
            f"regex: {self.get_regex()}",
        ]

        fixed_groups = [
            (i, g._fix[1]) for i, g in enumerate(self.groups) if g._fix is not None
        ]
        if fixed_groups:
            s.append("fixed groups:")
            s += [f"\t fixed #{i} to {v}" for i, v in fixed_groups]

        if not self.scanned:
            s.append("not scanned")
        else:
            s.append(f"scanned: found {len(self._matches)} files")
        return "\n".join(s)

    def __str__(self) -> str:
        """Human readable information (short)."""
        return f"{self.__class__.__qualname__}: {self.root}/ {self.get_regex()}"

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
        return get_date_names(self.groups)

    @overload
    def get_files(self, *, relative: bool = ..., nested: None = ...) -> list[Path]: ...

    @overload
    def get_files(
        self, *, relative: bool = ..., nested: Sequence[str | Sequence[str]] = ...
    ) -> list: ...

    def get_files(
        self,
        *,
        relative: bool = False,
        nested: Sequence[str | Sequence[str]] | None = None,
    ) -> list[Path]:
        """Return files that match the regex.

        Lazily scan files: if files were already scanned, just return
        the stored list of files.

        Parameters
        ----------
        relative:
            If True, filenames are returned relative to the finder
            root directory. If not, paths are absolute (default).
        nested:
            If not None, return nested list of filenames with each level
            corresponding to a group, or set of group. Last set in the list
            is at the innermost level. See :ref:`retrieve-files` for details.
        """

        def extract_files(matches: Sequence[FileMatch]) -> list[Path]:
            return [m.get_filename(relative=relative) for m in matches]

        def get_key(filematch: FileMatch, level: Sequence[str]) -> str:
            i_groups = []
            for name in level:
                i_groups += get_groups_indices(filematch.groups, name)
            i_groups = list(set(i_groups))
            i_groups.sort()
            return ":".join(
                [filematch.matches[i].get_match(parse=False) for i in i_groups]
            )

        def nest(
            matches: Sequence[FileMatch],
            levels: Sequence[Sequence[str]],
            *,
            relative: bool,
        ) -> list:
            if len(levels) == 0:
                return extract_files(matches)

            level = levels[0]
            files_grouped: list[list[FileMatch]] = []
            matches_by_value: dict[str, int] = {}
            # We need to sort files by their value.
            # We use all unparsed matches joined in a single string as a key
            # (using get_key). We store it in a dictionnary, the value being
            # the corresponding index
            for m in matches:
                key = get_key(m, level)
                if key not in matches_by_value:
                    matches_by_value[key] = len(matches_by_value)
                    files_grouped.append([])
                files_grouped[matches_by_value[key]].append(m)

            return [nest(grp, levels[1:], relative=relative) for grp in files_grouped]

        if not self.scanned:
            self.find_files()

        if nested is None:
            return extract_files(self._matches)

        nested = [[name] if isinstance(name, str) else name for name in nested]
        return nest(self._matches, nested, relative=relative)

    def fix(
        self,
        fixes: dict[Any, str | Any] | None = None,
        *,
        regex: bool = False,
        **fixes_kw: str | Any,
    ) -> None:
        """Fix groups to a value.

        Groups are selected with either their index in the pattern (starts at 0), or
        their name. If multiple groups share the same name, they are all fixed to the
        same value. Multiple date groups with the same date name can be fixed with a
        datetime object, see :doc:`/handling_dates`.

        Fixes value types depend on the group type:

        * *format group:* any value corresponding to the format (int for 'd' formats,
           str for 's' formats, etc.)
        * *date group:* any value corresponding to the format, or a :mod:`datetime`
           object from which the appropriate value will be extracted
        * *boolean group:* a bool selecting the 'true' or 'false' option
        * *enumeration group:* one of the (string) value defined in the enumeration

        Groups marked as :ref:`optional <opt>` can be fixed with None, in which case
        they will *not* appear in the filename.

        Groups can also be fixed with a list of any of the above: when scanning files
        all elements are considered by joining them with *OR* (``(value1|value2|...)``),
        and when generating filenames only the **first** element of the list is used.

        Parameters
        ----------
        fixes:
            Dictionnary of ``{group key: value}``.
        regex:
            If True, fix values are string used as-is as regular expression (not
            formatted, not escaped).
        fixes_kw:
            Same as `fixes`. Takes precedence.
        """
        if fixes is None:
            fixes = {}
        fixes.update(**fixes_kw)
        self.clear_cache()
        date_names = self.get_date_names()
        for key, value in fixes.items():
            if key in date_names and not (
                isinstance(value, dt.date)
                or (
                    isinstance(value, Sequence)
                    and all(isinstance(v, dt.date) for v in value)
                )
            ):
                raise TypeError(
                    f"Date pseudo-group '{key}' can only be fixed with a datetime "
                    f"object or list thereof (received {type(value)})."
                )
            for group in self.get_groups(key):
                group.fix(value, regex=regex)

    def unfix(self, *keys: GroupKey) -> None:
        """Unfix groups.

        Parameters
        ----------
        keys:
           Keys to select groups to unfix. If no key is provided, all groups will be
           unfixed.
        """
        if not keys:
            keys = tuple(range(self.n_groups))

        for key in keys:
            groups = self.get_groups(key)
            for g in groups:
                g.unfix()

        self.clear_cache()

    def add_filter(self, func: Callable[..., bool], **kwargs: Any) -> None:
        """Add a filter with which to select scanned files.

        When a file is scanned, if it matches the pattern, it will only be kept if
        `func` returns True when called. The filter will be applied to files already in
        the cache.

        Parameters
        ----------
        func
            Callable that takes in: the Finder instance, a :class:`.FileMatch` object,
            and optional kwargs. Returns True if the file is to be kept, False
            otherwise.
        kwargs
            Will be passed to the function when executed.
        """
        filt = self.filters.add(func, **kwargs)

        if self.scanned:
            self._matches = [m for m in self._matches if filt.is_valid(self, m)]

    def add_group_filter(
        self,
        key: GroupKey,
        func: Callable[..., bool],
        *,
        default_date: DefaultDate | None = None,
        on_parse_failure: Literal["raise", "pass_unparsed", "pass", "fail"] = "raise",
        **kwargs: Any,
    ) -> None:
        """Add a filter acting on a group match value.

        When a file is scanned, if it matches the pattern, it will only be kept if
        `func` returns True when called with the group parsed value. The filter will be
        applied to files already in the cache.

        Parameters
        ----------
        key
            Can be the index of a group in the pattern (starts at 0), or the name of a
            group. If multiple groups share the same name, values from all groups will
            be tested successively. If it is the name of a date pseudo-group, the
            function will receive a datetime object.
        func
            A function that takes the parsed value of the group and returns True if the
            corresponding file should be kept, or False otherwise.
        on_parse_failure
            How to act if the group fails to parse its value:

            * "raise": Raise a ValueError (default).
            * "pass_unparsed": Pass the unparsed string to the filter function. Cannot
              be used for date pseudo-groups.
            * "fail": fail the filter for this value (as if returning False).
            * "pass": pass the filter for this value (as if returning True).
        default_date
            Default value for elements if not found in the filename. It can be a mapping
            of elements or a :mod:`datetime` object (in which case the elements
            ``YmdHMSfz`` are used). Defaults to 1970-01-01 00:00:00 (naive). See
            :ref:`default_date` for details.
        kwargs
            Will be passed to the function.
        """
        filt: FilterByGroup | FilterByDate
        if key in self.get_date_names():
            if on_parse_failure == "pass_unparsed":
                raise KeyError(
                    "Cannot use 'on_parse_failure=\"pass_unparsed\"' "
                    "for pseudo-date groups."
                )

            filt = self.filters.add_by_date(
                func,
                key,
                default_date=default_date,
                on_parse_failure=on_parse_failure,
                **kwargs,
            )

        else:
            indices = get_groups_indices(self.groups, key)
            filt = self.filters.add_by_group(
                func, indices, on_parse_failure=on_parse_failure, **kwargs
            )

        if self.scanned:
            self._matches = [m for m in self._matches if filt.is_valid(self, m)]

    def remove_group_filters(self, *keys: str) -> None:
        """Remove group filters.

        Parameters
        ----------
        keys:
            Name of date pseudo-groups to remove filters for. If empty, all group
            filters will be removed.
        """
        date_names = self.get_date_names()
        if not keys:
            keys = tuple(date_names)

        for key in keys:
            if key in date_names:
                self.filters.remove_by_date(key)
            else:
                self.filters.remove_by_group(get_groups_indices(self.groups, key))

        self.clear_cache()

    def clear_filters(self) -> None:
        """Remove all filters."""
        self.filters.clear()
        self.clear_cache()

    def find_matches(
        self,
        filename: str | Path,
        *,
        relative: bool = True,
        pattern: str | re.Pattern | None = None,
    ) -> FileMatch | None:
        """Find matches for a given filename.

        Apply regex to `filename` and return the results as a :class:`.FileMatch`
        object. Fixed values are applied as normal. Filters are *not* applied.

        Parameters
        ----------
        filename
            Filename to retrieve matches from.
        relative
            True if the filename is relative to the finder root directory
            (default). If False, the filename is made relative before being
            matched.
        pattern
            Regex pattern to match the filename against (compiled or not). If left to
            None, it is automatically generated.

        Returns
        -------
        matches
            A :class:`.FileMatch` object, or None if the filename did not match.
        """
        filename = _to_path(filename)
        if not relative:
            filename = filename.relative_to(self.root)

        if pattern is None:
            pattern = self.get_regex()

        if isinstance(pattern, str):
            pattern = re.compile(pattern)
        m = pattern.fullmatch(str(filename))

        if m is None:
            return None

        if len(self.groups) != len(m.groups()):
            raise IndexError(
                "Not as many captured matches as pattern groups. "
                "Does one of the group regex contains a capturing group?"
            )

        match_list = [
            GroupMatch(grp, m.group(i + 1)) for i, grp in enumerate(self.groups)
        ]
        return FileMatch(self.root, filename, match_list)

    def make_filename(  # noqa: PLR0912
        self,
        fixes: Mapping[GroupKey, Any] | None = None,
        *,
        relative: bool = False,
        fixes_str: Mapping[GroupKey, str] | None = None,
        **kw_fixes: Any,
    ) -> Path:
        """Create a filename by supplying values for all groups.

        Replace groups with provided values. All groups must be either be fixed or given
        a value via arguments, except for optional groups.

        Only works if :attr:`regex_outside_groups` is set to False (default).

        Parameters
        ----------
        fixes
            A mapping of fixes ``{group key: value}``. For details, see :func:`fix`.
            Will (temporarily) override a previously fixed value. If fix is a list,
            first item will be used.
        relative
            If the filename should be relative to the finder root directory.
            Default is False.
        fixes_str
            A mapping of fixes that will be taken as-is, without any formatting. Takes
            precedence over other fixes arguments.
        kw_fixes
            Same as `fixes`. Takes precedence over it.

        Raises
        ------
        ValueError
            If ``regex_outside_groups`` is True.
        KeyError
            If a group is missing a fix value.
        """

        def format_fixed(group: Group) -> str | None:
            if group._fix is None:
                return "" if group.optional else None

            kind, value = group._fix
            if kind.startswith("list_"):
                value = value[0]
            if kind.endswith("regex"):
                return value

            if group.optional and value is None:
                return ""
            return group.add_presuffix(group.format(value))

        if self.regex_outside_groups:
            raise ValueError(
                "Cannot generate a valid filename if regex "
                "is present outside groups (`regex_outside_groups=True`)."
            )

        fixes = dict(fixes) if fixes is not None else {}
        fixes |= kw_fixes
        if fixes_str is None:
            fixes_str = {}

        # fixed_strings for each group, None means group is not fixed
        fixed_strings: list[str | None] = []
        # Start by fixed groups
        for group in self.groups:
            fixed_strings.append(format_fixed(group))

        # Fixes passed as arguments (to be formatted)
        for key, value in fixes.items():
            for i in get_groups_indices(self.groups, key):
                if value is None:
                    fixed_strings[i] = ""
                else:
                    group = self.groups[i]
                    fixed_strings[i] = group.add_presuffix(group.format(value))

        # Fixes passed (to be kept as-is)
        for key, value in fixes_str.items():
            for i in get_groups_indices(self.groups, key):
                fixed_strings[i] = value

        # build filename
        segments = self.segments.copy()
        for i, fixed_string in enumerate(fixed_strings):
            if fixed_string is not None:
                segments[2 * i + 1] = fixed_string
            else:
                raise KeyError(f"Group '{self.groups[i]!s}' has no fixed value.")

        filename = Path("".join(segments))
        if not relative:
            filename = self.root / filename
        return filename

    def set_pattern(self, pattern: str) -> None:
        """Set pattern, re-create group objects, remove all filters."""
        sep = re.escape(os.sep) if self.regex_outside_groups else os.sep
        if pattern.endswith(sep):
            self._file_type = "d"
            pattern = pattern.removesuffix(sep)

        self.clear_cache()
        self.clear_filters()
        self._pattern = pattern

        found_groups = self._find_groups(pattern)

        self.groups = []
        splits = [0]  # separation between groups
        for specs, start, end in found_groups:
            self.groups.append(GroupSpecs.from_string(specs).create_group())
            splits += [start, end + 1]
        splits.append(len(pattern))

        self.segments = [pattern[i:j] for i, j in itertools.pairwise(splits)]

    def _find_groups(self, pattern: str) -> list[tuple[str, int, int]]:
        """Find the groups within the pattern and their corresponding string indices.

        This implementation finds the matching pair defined by the attribute
        :attr:`_group_delimiters`. If a group opening is found without an ending it will
        raise.

        Returns
        -------
        groups
            Return for each group, in order of appearance in the pattern, a tuple of the
            string specification of the group (without delimiters) and indices of the
            first and last characters of the group (including delimiters).
        """
        grp_prefix, grp_start, grp_end = self.group_delimiters
        pattern_starts = re.escape(f"{grp_prefix}{grp_start}")
        find_next = re.compile(f"({re.escape(grp_start)}|{re.escape(grp_end)})")

        groups_starts = [m.start() for m in re.finditer(pattern_starts, pattern)]

        output: list[tuple[str, int, int]] = []
        for start in groups_starts:
            end = None
            level = 1
            start_spec = start + len(grp_prefix) + len(grp_start)
            end_spec = 0
            for m in find_next.finditer(pattern, pos=start_spec):
                if m.group() == grp_start:
                    level += 1
                elif m.group() == grp_end:
                    level -= 1
                    if level == 0:  # matching parenthesis
                        end = m.end() - 1
                        end_spec = m.start() - 1
                        if end_spec <= 0:
                            raise RuntimeError(
                                f"Error finding groups in pattern '{pattern}'"
                            )
                        break

            if end is None:  # did not find matching parenthesis
                end = start + 6
                substr = pattern[start:end]
                if end < len(self._pattern):
                    substr += "..."
                raise ValueError(f"No group end found for '{substr}'")

            output.append((pattern[start_spec : end_spec + 1], start, end))

        return output

    def get_regex_subdirs(self) -> list[str]:
        """Return regular expressions for each sub-directory.

        Only split outside of groups, path separator in group regexes are kept.
        """
        rgx_subdirs = [""]

        for i, segment in enumerate(self.segments):
            if i % 2 == 0:
                if not self.regex_outside_groups:
                    seg_split = segment.split(os.sep)  # noqa: PTH206
                    seg_split = [re.escape(s) for s in seg_split]
                else:
                    seg_split = segment.split(re.escape(os.sep))

                rgx_subdirs[-1] += seg_split[0]
                rgx_subdirs += seg_split[1:]
            else:
                rgx_subdirs[-1] += self.groups[(i - 1) // 2].get_regex()

        return rgx_subdirs

    def _join_regex_subdirs(self, regex_subdirs: list[str]) -> str:
        return re.escape(os.sep).join(regex_subdirs)

    def get_regex(self) -> str:
        """Return Finder regular expression."""
        return self._join_regex_subdirs(self.get_regex_subdirs())

    def find_files(self) -> None:
        """Find files to scan and store them in cache.

        See :ref:`find-files` for details. Is automatically called when accessing
        :attr:`matches`, :attr:`files` or :func:`get_files`.
        """
        if self.scanned:
            self.clear_cache()

        if not self.root.is_dir():
            raise RuntimeError(
                f"Root directory '{self.root!s}' is inaccessible, or not a directory."
            )

        if self.scan_everything:
            self._find_files_scan_everything()
        else:
            self._find_files_subdirectories()

        self._matches.sort(key=lambda x: x.get_filename())

        logger.debug("Found %d files matching and filtered", len(self._matches))
        if len(self._matches) == 0:
            logger.info("Found no matching files (after filtering)")

        self.scanned = True

    def _add_file(self, filename: Path, pattern: re.Pattern) -> None:
        """Add file to cache if it matches pattern and pass filters."""
        filematch = self.find_matches(filename, relative=True, pattern=pattern)
        if filematch is not None and self.filters.is_valid(self, filematch):
            self._matches.append(filematch)

    def _walk(self) -> Generator[tuple[int, Path, list[str], list[str]]]:
        """Recursively iterate over directories and files.

        A thin wrapper over :func:`os.walk`.

        Returns
        -------
        depth: int
            Depth of current directory.
        dirpath: Path
            Path of current directory, relative to root directory.
        dirnames: list[str]
            List of directories in current directory. May be edited in-place to select
            sub-directories to explore.
        filenames: list[str]
            List of filenames in current directory.
        """
        # to replace by self.root.walk when dropping 3.11 support
        for dirpath_str, dirnames, filenames in os.walk(
            self.root, followlinks=self.follow_symlinks, onerror=_handle_walk_error
        ):
            dirpath = Path(dirpath_str)
            depth = len(dirpath.relative_to(self.root).parts)
            yield depth, dirpath, dirnames, filenames

    def _get_scanned_restricted_type(
        self, dirnames: Sequence[str], filenames: Sequence[str]
    ) -> list[str]:
        out = []
        for c in set(self._file_type):
            if c == "f":
                out += list(filenames)
            elif c == "d":
                out += list(dirnames)
            else:
                raise KeyError(f"Unknown file type key '{c}', must be one of 'fd'")
        return out

    def _find_files_scan_everything(self) -> None:
        """Find files in all sub-directories.

        Because having to check if a sub-directory matches the pattern is difficult,
        this allows for more exotic patterns where a folder separator can appear in a
        capturing group, by example for optional sub-directories.

        This will scan the whole filetree under :attr:`root` and check every file found,
        which can be significant work in some cases.
        """
        pattern = re.compile(self.get_regex())

        for depth, dirpath, dirnames, filenames in self._walk():
            logger.debug(
                "Scanning in %s (depth %d/%d)", dirpath, depth, self.MAX_SCAN_DEPTH
            )
            found = self._get_scanned_restricted_type(dirnames, filenames)
            if depth > self.MAX_SCAN_DEPTH:
                dirnames.clear()

            logger.debug("Found %d files", len(found))
            _log_list(logger, found, level=logging.DEBUG)
            for f in found:
                self._add_file((dirpath / f).relative_to(self.root), pattern)

    def _find_files_subdirectories(self) -> None:
        """Find files checking sub-directories along the way.

        Each sub-directory must match against its corresponding part of the generated
        regular expression. This is ill suited if any group contains a folder
        separator. But it will limit the number of sub-directories to explore and
        thus the number of files to check.
        """
        regex_subdirs = self.get_regex_subdirs()
        regex = self._join_regex_subdirs(regex_subdirs)

        if any(re.escape(os.sep) in rgx for rgx in regex_subdirs):
            raise ValueError(
                f"Path separator in subdirectory regex {regex_subdirs}. Use "
                "`scan_everything=True` if you need a path separator in a group regex."
            )

        full_pattern = re.compile(regex)
        subpatterns = [re.compile(rgx) for rgx in regex_subdirs]
        maxdepth = len(subpatterns) - 1

        for depth, dirpath, dirnames, filenames in self._walk():
            pattern = subpatterns[depth]

            logger.debug("Looking in %s (depth %d/%d)", dirpath, depth, maxdepth)
            if depth < maxdepth:
                logger.debug(
                    "Found %d directories to match against %s",
                    len(dirnames),
                    pattern.pattern,
                )
                _log_list(logger, dirnames, level=logging.DEBUG)

                # Removes directories not matching regex
                to_remove = [d for d in dirnames if not pattern.fullmatch(d)]
                for d in to_remove:
                    dirnames.remove(d)

            else:
                found = self._get_scanned_restricted_type(dirnames, filenames)
                dirnames.clear()  # look no deeper

                logger.debug("Found %d files", len(found))
                _log_list(logger, found, level=logging.DEBUG)

                for f in found:
                    self._add_file((dirpath / f).relative_to(self.root), full_pattern)

    def clear_cache(self) -> None:
        """Clear the cache."""
        self.scanned = False
        self._matches.clear()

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
        selected = get_groups_indices(self.groups, key)
        return [self.groups[i] for i in selected]
