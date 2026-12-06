"""Find files on disk following a given pattern."""

from importlib.metadata import version

from .dates import make_date_groups
from .finder import Finder, find, make_filename

__version__ = version("filefinder")

__all__ = ["Finder", "find", "make_date_groups", "make_filename"]
