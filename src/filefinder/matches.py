"""Matches management."""

import logging
import warnings
from collections.abc import Iterator, Sequence
from enum import StrEnum
from pathlib import Path
from typing import Any

from .dates import DateParser, DefaultDate
from .group import Group, GroupKey, GroupList

logger = logging.getLogger(__name__)


class ParseStatus(StrEnum):
    """Status of parsing."""

    FAILED = "The match string could not be parsed successfully."
    """"""  # force sphinx to document
    NOT_PARSED = "The match string has not been parsed yet."
    """"""


class GroupMatch:
    """Value extracted from a filename for a single group.

    Parameters
    ----------
    group
        Corresponding group object.
    match_str
        String that matched the group. None if the group was not present in the
        filename.
    """

    def __init__(self, group: Group, match_str: str | None) -> None:
        self.group: Group = group
        """Group used to get this match."""
        self.match_str: str = match_str if match_str is not None else ""
        """String matched in the filename."""
        self._parsed: Any | ParseStatus = ParseStatus.NOT_PARSED

    def __repr__(self) -> str:
        """Human readable information."""
        return f"{self.group!s} = {self.match_lazy_parsed!r}"

    @property
    def match_parsed(self) -> Any | ParseStatus:
        """Return value or status if failing to parse.

        Returns :attr:`ParseStatus.FAILED` if an exception is thrown when trying to
        parse the match.
        """
        if self._parsed is ParseStatus.NOT_PARSED:
            if self.group.optional and self.match_str == "":
                self._parsed = None
            else:
                try:
                    self._parsed = self.group.parse(self.match_str)
                except ValueError as e:
                    self._parsed = ParseStatus.FAILED
                    logger.debug(
                        "Failed to parse for group %s, got error: %s",
                        str(self.group),
                        str(e),
                    )
        return self._parsed

    @property
    def match_lazy_parsed(self) -> Any:
        """Return parsed value if already parse, matched string otherwise.

        This does not trigger parsing.
        """
        if self._parsed is ParseStatus.NOT_PARSED or self._parsed is ParseStatus.FAILED:
            return self.match_str
        return self._parsed

    def can_parse(self) -> bool:
        """Return if the match can be parsed."""
        return self.match_parsed is not ParseStatus.FAILED

    def get_match(self, *, parse: bool = True, raise_on_unparsed: bool = True) -> Any:
        """Get match string or value.

        Parameters
        ----------
        parse
            If True (default) return the parsed value instead of the matched string.
        raise_on_unparsed
            If True (default), will raise an error if the parsed value was asked but the
            parsing failed. If False, return the string match instead.

        Raises
        ------
        ValueError
            Could not parse the match.
        """
        if parse:
            if self.can_parse():
                return self.match_parsed

            if raise_on_unparsed:
                raise ValueError(
                    f"Failed to parse value '{self.match_str}' "
                    f"for group '{self.group!s}'."
                )
        return self.match_str


class FileMatch(GroupList):
    """Store matches found for a filename.

    Matches can be directly accessed by indexing: ``filematch[group_name]``.

    Parameters
    ----------
    root
        Root directory containing files.
    filename
        Filename from which matches are extracted, relative to root directory.
    matches
        Matches for every group.
    """

    def __init__(
        self, root: Path, filename: Path, matches: Sequence[GroupMatch]
    ) -> None:
        self.root: Path = root
        """Root directory containing files."""
        self.filename: Path = root / filename
        """Corresponding filename, absolute path."""
        self.matches: list[GroupMatch] = list(matches)
        """Matches for every group."""
        self.groups: list[Group] = [m.group for m in matches]
        """Groups present in the pattern."""

    def __repr__(self) -> str:
        """Human readable information."""
        space = " " * 4
        return "\n".join(
            [
                f"{self.__class__.__name__}[{self.get_filename(relative=True)}]",
                f"{space}{{{', '.join([str(m) for m in self.matches])}}}",
            ]
        )

    def __str__(self) -> str:
        """Human readable information."""
        return f"FileMatch[{self.get_filename(relative=True)}]"

    def __getitem__(self, key: GroupKey) -> Any:
        """Get first parsed value corresponding to key."""
        return self.get_value(key, parse=True)

    def __iter__(self) -> Iterator[GroupMatch]:
        """Iterate over matches."""
        return iter(self.matches)

    def __len__(self) -> int:
        """Return number of matches."""
        return len(self.matches)

    def get_filename(self, *, relative: bool = False) -> Path:
        """Get filename corresponding to matches.

        Parameters
        ----------
        relative
            If True, return relative to the finder root directory. If not, return as
            absolute path (default).
        """
        if relative:
            return self.filename.relative_to(self.root)
        return self.filename

    def get_values(
        self,
        key: GroupKey,
        *,
        parse: bool = True,
        default_date: DefaultDate | None = None,
    ) -> list[Any]:
        """Get matched values corresponding to key.

        Return a list of values, even if only one group is selected.

        Parameters
        ----------
        key
            Group(s) to select, either by index or name.
        parse
            If True (default), return the parsed value. If False return the
            matched string.
        default_date
            If `key` corresponds to a date pseudo-group, the date elements to use as
            defaults if elements are missing from the filename. It can be a mapping of
            elements or a :mod:`datetime` object (in which case the elements
            ``YmdHMSf[z]`` are used). Defaults to 1970-01-01 00:00:00 (naive). See
            :ref:`default_date` for details.
        """
        matches = self.get_matches(key)

        if key in self.get_date_names():
            return [DateParser(matches, default_date).parse()]

        return [m.get_match(parse=parse) for m in matches]

    def get_value(
        self,
        key: GroupKey,
        *,
        parse: bool = True,
        default_date: DefaultDate | None = None,
    ) -> Any:
        """Get matched value corresponding to key.

        Return a single value. If multiple groups correspond to ``key``, the value of
        the first one to appear in the pattern is returned. Warn if not all values are
        equal.

        Parameters
        ----------
        key
            Group(s) to select, either by index or name.
        parse
            If True (default), return the parsed value. If False return the
            matched string.
        default_date
            If `key` corresponds to a date pseudo-group, the date elements to use as
            defaults if elements are missing from the filename. It can be a mapping of
            elements or a :mod:`datetime` object (in which case the elements
            ``YmdHMSf[z]`` are used). Defaults to 1970-01-01 00:00:00 (naive). See
            :ref:`default_date` for details.

        Raises
        ------
        KeyError
            No group was found for key.
        """
        values = self.get_values(key, parse=parse, default_date=default_date)
        if len(values) == 0:
            raise KeyError(f"No group was found for key '{key}'")
        if len(values) > 1 and any(v != values[0] for v in values[1:]):
            warnings.warn(
                f"Different parsed values for key {key} ({values!r})", stacklevel=1
            )

        return values[0]

    def get_matches(self, key: GroupKey) -> list[GroupMatch]:
        """Get GroupMatch objects corresponding to key.

        Parameters
        ----------
        key
            Group(s) to select, either by index or name.
        """
        selected = self.get_groups_indices(key)
        return [self.matches[k] for k in selected]
