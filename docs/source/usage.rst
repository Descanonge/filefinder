
.. currentmodule:: filefinder

Usage
-----

.. _create-finder:

Create the Finder object
========================

The main entry point of this package is the :class:`.Finder` class.
It takes in a pattern specifying the filename structure to scan for.
The parts that vary from file to file are indicated in the pattern by
named groups, similarly to glob wildcards but more precise.
Behind the scenes, the Finder object will transform the pattern into a regular
expression to match against filenames.

As an example, to find files contained in the ``/data`` directory that follow
the structure ``depth_[depth]/[year]/variable_[year]-[month]-[day].nc``:

.. code:: python

    from filefinder import Finder
    finder = Finder(
        "depth_%(depth:fmt=.1f)/%(Y)/variable_%(Y)-%(m)-%(d).nc",
        root="/data"
    )

.. seealso::

    Details on how to write the pattern are available at: :doc:`pattern`.

.. seealso::

    Details on how to deal with dates are available at: :doc:`handling_dates`.

.. tip::

    Scanning files and generating filenames is possible through quick functions
    :func:`~.finder.find` and :func:`~.finder.make_filename` (which are thin
    wrappers around the more complete class-based approach presented in this
    documentation).

.. _cache:

Cache
+++++

Whenever the :class:`.Finder` scans for files, it will cache the results (check
:ref:`retrieve-files` to see how to scan files and access the results).
Changing some options may clear the cache:

* changing the value of properties :attr:`~.Finder.scan_everything`,
  :attr:`~.Finder.regex_outside_groups`, :attr:`~.Finder.follow_symlinks` or
  :attr:`~.Finder.file_type` will clear the cache
* changing the value of :attr:`~.Finder.pattern` or
  :attr:`~.Finder.group_delimiters` will clear the cache, re-create group
  objects, and remove all filters.
* removing filters (via :meth:`~.Finder.clear_filters` or
  :meth:`~.Finder.remove_group_filters`) will clear the cache. Adding a filter
  will remove files from the cache that do not pass that new filter.


Restrict values
===============

When scanning for files, the files to keep can be restricted using two main
ways: fixing groups to specific values, and/or run arbitrary filters on those
filenames.

.. _fixing:

Fixing
++++++

Each group can be fixed to: a value, a set of possible values, or a specific
regular expression. Fixing groups is done with the :meth:`.Finder.fix` method.
Groups can be selected either by their index in the filename pattern (starting
from 0), or by their name. If using a name, all groups with that name will be
fixed to the same value.

The type of the fix value depend on the :ref:`group type <group-types>`:

* **format group:** any value corresponding to the format (int for 'd' formats,
  str for 's' formats, etc.)
* **date group:** any value corresponding to the format, or a :mod:`datetime`
  object from which the appropriate value will be extracted
* **boolean group:** a bool selecting the 'true' or 'false' option
* **enumeration group:** one of the (string) value defined in the enumeration
  (any other will raise a KeyError)

Additionally, groups marked as :ref:`optional <opt>` can be fixed with None, in
which case they will *not* appear in the filename.

Groups can also be fixed with a list of any of the above: when scanning files
all elements are considered by joining them with *OR* (``(value1|value2|...)``),
and when generating filenames only the **first** element of the list is used.

Finally, groups can be fixed to a specific regular expression by passing
argument ``regex=True``: it will be used as-is, *ie* not formatted or escaped.

For instance with the pattern
``%(depth:fmt=.1f)/%(Y)/Temperature_%(Y)-%(m)-%(d).nc``:

.. code:: python

    >>> finder.fix(depth=3.0)
    will be formatted as "3\.0"
    >>> finder.fix(depth="[a-z]+", regex=True)
    will be kept as is

We could keep only the files corresponding to January:

.. code:: python

    finder.fix(m=1)

We could also select specific days using a list:

.. code:: python

  finder.fix(d=[1, 3, 5, 7])

When fixing a date pseudo-group to a :mod:`datetime` object, all individual
groups will be fixed with the corresponding element:

.. code:: python

    import datetime as dt

    finder = Finder("%(Y)-%(m)-%(d).txt")
    finder.fix(date=dt.datetime(2000, 1, 1))
    # is equivalent to
    finder.fix(Y=2000, m=1, d=1)

    finder = Finder("%(Y:date=start)-%(m:date=start)-%(d:date=start).txt")
    finder.fix(start=dt.datetime(2000, 1, 1))
    # is equivalent to
    finder.fix(start__Y=2000, start__m=1, start__d=1)

.. important::

   Fixing to a list of dates is not equivalent to selecting those exact dates
   because each element is fixed independently of the other. For instance,
   fixing to ``[datetime(2000, 1, 10), datetime(2000, 2, 15)]`` will select four
   dates: 2000-01-10, 2000-01-15, 2000-02-10, 2000-02-15.

   To select specific dates, use a filter:

   .. code:: python

        finder.add_group_filter("date", lambda d: d in dates)


.. note::

   Fixed values can be changed/overwritten at any time, or unfixed using the
   :meth:`.Finder.unfix` method.


.. _filtering:

Filtering
+++++++++

Using regular expressions makes for a very efficient way to find files that
follow a specific pattern. However, they cannot deal with advanced logic. Thus,
**after** being "validated" by the regular expression, a file can be subjected
to any number of filters. They are two kinds of filters available: **basic**
filters and **group** filters.

A basic filter is a function has the following signature:

.. py:function:: basic_filter(finder, filematch, **kwargs)
    :no-index:

    :param Finder finder: The finder object.
    :param FileMatch filematch: The matches associated to this filename. See
        :ref:`retrieve-information` for details.
    :param ~typing.Any kwargs: Additional keywords passed to the filter.

    :returns: True if the file is to be kept, False otherwise.


Any number of filters can be added using :meth:`.Finder.add_filter`. They will
be applied to each file, in the order they were added. If any filter discards
the file (*ie* it returns False), the file will not be kept (and the next
filters won't run). Filters can be removed with :meth:`.Finder.clear_filters`.

.. important::

   Adding a new filter will filter the files already scanned, and removing
   filters will clear the :ref:`cache <cache>`.

.. note::

   The same filter can be applied multiple times with different keyword
   arguments:

   .. code:: python

        finder.add_filter(some_filter, value=1.)
        finder.add_filter(some_filter, value=3.5)

Very often, it is enough to have a filter operate on just the value from a
single group. To that end, one can create a **group** filter by using
:meth:`.Finder.add_group_filter`. This requires a function which acts on a
single value.

For instance, let's say we only need days that are even:

.. code:: python

    finder.add_group_filter("d", lambda d: d % 2 == 0)

or where some parameters starts with a specific value:

.. code:: python

    finder.add_group_filter("string_param", lambda s: s.startswith("a_"))

When adding a filter for a date pseudo-group, the filter function will receive a
datetime object constructed from the relevant matches in the filename:

.. code:: python

    finder.add_group_filter("date", lambda d: d > datetime(2018, 6, 15))

Multiple groups can be tied to a same filter, for instance if there are multiple
groups with the same name. The function will successively run for all the values
parsed from these groups.

Group filters can be removed with :meth:`.Finder.remove_group_filters`.

.. note::

   If a group fails to parse its match, the filter behavior is dictated by the
   *on_parse_failure* option: it can raise an error, pass the unparsed string
   to the filter function, pass or fail that value (and continue as normal).
   See :meth:`.Finder.add_group_filter`.

.. _find-files:

Find files
==========

.. _retrieve-files:

Retrieve files
++++++++++++++

Files found on disk can be accessed with:

* :attr:`.Finder.files`: a list of absolute filenames as :class:`pathlib.Path`
  objects.
* :attr:`.Finder.matches`: a list of :class:`.FileMatch` objects each containing
  a filename and group values parsed from it.
* :attr:`.Finder.get_files()` which provides some additional options.

All three will automatically scan the disk for files if needed and cache the
results for later access. Files can be scanned manually with
:meth:`.Finder.find_files`. The files are stored in alphabetical order.

:meth:`~.Finder.get_files` can return paths relative to the root directory by
passing *relative=True*. It can also return filenames in nested lists. To that
end, one must provide the ``nested`` argument with a list that specifies the
order in which groups must be nested. Each element of the list gives:

* a group, by index or name, so that files be grouped together based on the
  value of that group
* multiple groups, by a tuple of indices or names, so files are grouped based
  on the combination of values from those groups.

For instance with the pattern ``depth_%(depth:fmt=.1f)/%(Y)-%(m)-%(d).nc``, if
we ask to group by values of 'depth':

.. code:: python

    >>> finder.get_files(nested=["depth"])
    [
      [  # depth = 0
        "/data/depth_0.0/2012-01-01.nc",
        "/data/depth_0.0/2012-01-02.nc",
        ...
      ],
      [ # depth = 1.5
        "/data/depth_1.5/2012-01-01.nc",
        "/data/depth_1.5/2012-01-02.nc",
        ...
      ],
      ...
    ]

We obtain as many lists as different values found for 'depth'. Because we
did not specify any other group, the nesting stop there. But we could chose
to *also* group by the year:

.. code:: python

    >>> finder.get_files(nested=["depth", "Y"])
    [
      [ # depth = 0
        [  # Y = 2012
        "/data/depth_0.0/2012-01-01.nc",
        "/data/depth_0.0/2012-01-02.nc",
        ...
        ],
        [  # Y = 2013
            "/data/depth_0.0/2013-01-01.nc",
            "/data/depth_0.0/2013-01-02.nc",
            ...
        ],
        ...
      ],
      [ # depth = 1.5
        ...
      ],
      ...
    ]

Or if we wanted to group by date as well we can specify multiple groups for
one nesting level:

.. code:: python

    >>> finder.get_files(nested=["depth", ("Y", "m", "d")])
    [
      [ # depth = 0
        ["/data/depth_0.0/2012-01-01.nc"],
        ["/data/depth_0.0/2012-01-02.nc"],
        ...
      ],
      [ # depth = 1.5
        ["/data/depth_1.5/2012-01-01.nc"],
        ["/data/depth_1.5/2012-01-02.nc"],
        ...
      ],
      ...
    ]

.. note::

   In the example above, it would be equivalent to use ``nested=["depth",
   "date"]``, see :doc:`handling_dates`.

.. _retrieve-information:

Retrieve information
++++++++++++++++++++

As some metadata might only be found in the filenames, FileFinder offer the
possibility to retrieve it easily. Information about a scanned file is stored in
a :class:`.FileMatch` object. It contains the filename, root directory, and
match for each group of the pattern.

The property :attr:`.Finder.matches` contains a list of FileMatch objects
corresponding to files scanned from disk. One can also get a FileMatch for any
filename by calling :meth:`.Finder.find_matches`.

Accessing the FileMatch with a group index or name will return a **parsed**
value::

  >>> filematch = finder.matches[0]
  >>> filematch["depth"]
  0.0  # a float, parsed from the filename

This method is fine for most cases, but for some more complex patterns it is
possible to encounter some issues:

* When using a group name, the first group in the pattern with that name is
  taken. A warning is issued if there are multiple groups of that name with
  differing values.
* The parsing of a value from the filename can fail for various reasons, in that
  case an error will be raised.

For more flexibility :meth:`.FileMatch.get_values` will return a list of values
corresponding to the selected group(s). :meth:`.FileMatch.get_value` will return
the first element of that list, raise if the list is empty or warn if the values
are not all equal. Both function can be given the argument ``parse`` to choose
whether to use the parsed value or just the string that matched. Note that
FileMatch will only parse the value when requested, not at construction.

.. note::

   ``matches[key]`` is a thin wrapper around
   ``matches.get_value(key, parse=True)``.

Using the name of a date pseudo-group will return a datetime object constructed
from relevant matches, see :ref:`date-parsing` for details:

.. code:: python

    >>> finder = Finder("A_%(Y)%(m)%(d).txt")
    >>> filematch = finder.find_matches("20120101.txt")
    >>> filematch["date"]
    datetime.datetime(2012, 1, 1, 0, 0)

.. _directories-in-pattern:

Directories in pattern
++++++++++++++++++++++

If the pattern contains path separators the :class:`~.finder.Finder` will
explore sub-directories to find the files.

.. note::

    If the pattern ends in a path separator, only directories will be scanned:

    .. code:: python

        Finder("only/directories/")

    You can also restrict the search to only files or only directory with the
    parameter :attr:`~.Finder.file_type`.

The scanning process is as follows: the Finder first generates a regular
expression based on the pattern and the fixed values. This expression is meant
to match paths relative to the root directory and have a capturing group for
each pattern group.
It then explores all sub-directories to find matching files using one of
two methods.

1. By default, the regular expression is split at each path separator
   occurrence, so that we can eliminate folders that do not match the pattern
   and avoid exploring irrelevant sub-directories.
   It cannot deal with path separator inside group regexes.
2. For those more complicated patterns, by setting the parameter
   :attr:`~.Finder.scan_everything` to true, we will explore all sub-directories
   up to a depth of :attr:`.Finder.MAX_SCAN_DEPTH`.

In both cases, when a file is found, the whole regular expression is applied and
if it is successful the filters are applied next.

The second method can be more costly for some directory structures ---with many
siblings folders for instance--- but can deal with more exotic patterns. A
likely example could be that of an optional directory::

  >>> "basedir/%(subdir:bool=subdir_name/:)rest_of_pattern"
  basedir/rest_of_pattern
  basedir/subdir_name/rest_of_pattern

.. note::

   On windows, do not forget to escape the path separator (backslash) and/or use
   raw strings (see :ref:`python docs <string-escape-escaped-char>`):

   .. code:: python

        Finder("A\\my_files.txt")
        Finder(r"A\my_files.txt")
        Finder("A.*\\\\my_files\\.txt", regex_outside_groups=True)
        Finder(r"A.*\\my_files\.txt", regex_outside_groups=True)

.. tip::

   FileFinder is logging information at the DEBUG level about the pattern
   parsing, file scanning, and date parsing, useful for debugging! Set the
   logging level in your scripts with:

   .. code:: python

        import logging
        logging.basicConfig(level=logging.DEBUG)

.. _generate-filenames:

Generate filenames
==================

Using the information contained in the filename pattern we can also generate
arbitrary filenames. This is done with :meth:`.Finder.make_filename`. Any group
that does not already have its value :ref:`fixed <fixing>` must have a value
supplied as argument, excepted for :ref:`optional <opt>` groups.

So for the pattern ``depth_%(depth:fmt=.1f)/%(Y)-%(m)-%(d)%(id:fmt=d:pre=_:opt).txt``:

.. code:: python

    >>> finder.make_filename(depth=1.5, Y=2012, m=1, d=5, id=0)
    "/data/depth_1.5/2012-01-05_0.txt"

Optional group 'id' can be left empty:

.. code:: python

    >>> finder.make_filename(depth=1.5, Y=2012, m=1, d=5)
    "/data/depth_1.5/2012-01-05.txt"

As always, we can use an equivalent datetime object:

.. code:: python

    >>> finder.make_filename(depth=1.5, date=date(2012, 1, 5))
    "/data/depth_1.5/2012-01-05.txt"

If a group is fixed, we do not need to supply a value. It can always be
overridden without affecting it:

.. code:: python

    >>> finder.fix(depth=2., Y=2014)
    >>> finder.make_filename(m=5, d=1)
    "/data/depth_2.0/2014-05-01.txt"

    >>> finder.make_filename(Y=2015, m=6, d=1)
    "/data/depth_2.0/2015-06-01.txt"
    # Y is still fixed to 2014
