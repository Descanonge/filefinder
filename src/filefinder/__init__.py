"""Find files on disk following a given pattern."""

from importlib.metadata import version

from .finder import Finder, find, make_filename
from .group import make_date_groups

__version__ = version("filefinder")

__all__ = ["Finder", "find", "make_date_groups", "make_filename"]
