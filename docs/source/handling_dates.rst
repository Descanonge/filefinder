
.. role:: python(code)
    :language: python

Handling dates
--------------

When working with dates, it is necessary to deal with multiple individual
elements: year, month, day, etc. The package makes this easier by allowing to
quickly specify date elements in the pattern and to refer to multiple elements
as a single pseudo-group.

When creating groups from a pattern, FileFinder can create groups that
correspond to a specific **date element**. Multiple date groups with the same
**date name** can be managed as a single pseudo-group when fixing, filtering,
parsing, or generating filenames.

.. seealso::

    See :ref:`date-groups` for details on how to create and address date groups.

For instance, in the following pattern we can manage all date groups with the
"date" pseudo-group:

.. code:: python

    from filefinder import Finder

    finder = Finder("Daly_%(Y)-%(m)-%(d).txt")

when fixing and filtering:

.. code:: python

    import datetime as dt
    finder.fix(date=dt.date(1921, 4, 16))
    finder.add_group_filter(date=lambda d: d > dt.datetime(1900, 1, 1))

or when parsing the date:

.. code:: python

    >>> filematch = finder.find_matches("A_2003-10-23.txt")
    >>> filematch["date"]
    datetime.datetime(2003, 10, 23, 0, 0)


If we have multiple dates in a single filename we may need multiple dates that
can be managed independently:

.. code:: python

    >>> finder = Finder("Ada_%(F:date=birth)_%(F:date=death).txt")
    >>> filematch = finder.find_matches("Ada_1815-12-10_1852-11-27.txt")
    >>> filematch["birth"]
    datetime.datetime(1815, 12, 10, 0, 0)

.. _date-elements:

Date elements
=============

FileFinder defines a number of available date elements that *mostly* follow the
specification of :ref:`strftime-strptime-behavior` and `strftime
<https://linux.die.net/man/3/strftime>`__.

.. table::
   :widths: 5 30 20 5

   .. include:: _date_elements_table.rst

.. warning::

   In FileFinder, ``T`` does not have colons separators ``:``, and ``x`` does
   not follow the current locale format.

.. rubric:: Implementation and extension

Each date element is defined as a subclass of :class:`.DateElement` that defines
their name, default regex, format, and some methods that are used when parsing.
In particular, :meth:`.DateElement.datetime_to_value` extracts the element value
from a datetime object.

.. warning::

    :meth:`~.DateElement.datetime_to_str` extracts the value and format it
    according to the element *default format*. Group objects should extract the
    value and format it using their own (possibly user-defined) format string.

.. tip::

   :func:`.datetime_to_value` and :func:`.datetime_to_str` are convenience
   wrappers around those methods.


More elements can be added or replaced easily: any new :class:`.DateElement`
subclass that defines a :attr:`~.DateElement.key` attribute will be stored in
the :class:`~.DATE_ELEMENTS` registry with that key. They will automatically be
available in group definition and date parsing. Existing date elements objects
can also be directly modified. For instance to change the default regex:
:python:`DATE_ELEMENTS["Y"].regex = ...`

.. _date-parsing:

Date parsing
============

FileFinder can create :class:`~datetime.datetime` objects from matches
corresponding to date groups. For instance:

.. code:: python

    >>> finder = Finder("%(Y)-%(m)-%(d).txt")
    >>> filematch = finder.find_matches("2026-11-20.txt")
    >>> filematch["date"]
    datetime.datetime(2026, 11, 20, 0, 0)

Or when scanning from disk:

.. code:: python

    filematch = finder.matches[0]
    filematch["date"]

The parsing is managed by :class:`.DateParser`, who essentially prepares
elements before sending them to :meth:`datetime.datetime.strptime`. Some
elements may not be available on all platforms, see
:ref:`strftime-strptime-behavior`.

If a timestamp element ``s`` is present, the timezone ``z`` will be parsed
separately and the parser will use :meth:`~datetime.datetime.fromtimestamp`
ignoring all other elements. Parsing may not be accurate to the microsecond when
years are too far from the epoch.

If multiple groups have different values for the same element, an exception will
be raised. However, strptime does not check for the coherence across elements.
For instance, if elements ``Ymd`` and ``j`` correspond to different dates, one
of them will be chosen and the other ignored (as far as I know, this is
undefined behavior).

.. _default_date:

Default date
++++++++++++

The filename may be missing information to fully reconstruct the date. For
instance the filename may only contain the month and day, but you may know the
value of the year. Missing information can be specified with the
``default_date`` argument. It can be:

- a datetime object from which will be extracted elements ``Ymd`` for a :class:`~.datetime.date` and ``YmdHMSf`` for a :class:`~.datetime.datetime`.
  If the object is offset-aware, the timezone info ``z`` will also be extracted.
- a mapping containing any elements, as a string used directly or a value that
  will be formatted appropriately. They will complete default elements
  corresponding to 1970-01-01 00:00:00 (naive).

For instance: :python:`default_date=dt.datetime(1950, 1, 1)`, or to get
offset-aware objects :python:`default_date={"tzinfo": dt.UTC}`.

Timezone
++++++++

Filefinder considers :ref:`naive <datetime-naive-aware>` datetime objects (that
do not have timezone information specified) as UTC.

Unless a match contains timezone information (``%(z)``) or the `default_date`
has been given `tzinfo`, the returned date will be naive. Filefinder considers
naive objects as UTC, so if no timezone information is available it will parse
everything as if UTC.

Multi-element composition
+++++++++++++++++++++++++

To parse a date from the week day and week number, the parser needs both
information on the day of the week (elements ``a, A, u`` or ``w``) and the week
number (elements ``U`` or ``W``). If only one part of the information is
present:

- If other groups contain information about the month and day, the week part
  will simply be ignored. For instance the pattern ``"%(Y)%(m)%(d)_%(a)"``
  ("20261025_Sun") will ignore the information about the week day, and it will
  not check if the day of week is coherent with the rest of the date.
- Otherwise, the parser will raise an exception. You may use the default date to
  supply the missing elements.

Similarly, when parsing the hour from a 12-hour clock, the parser will need
element ``I`` and either ``p`` or ``P``, and unless the hour can be inferred
from another element an exception will be raised.

Locale
++++++

The parser uses the current time locale. It only intervenes in the names of
months and week days. By using :meth:`.DateElement.prepare` any locale could be
passed as argument, open an issue if that is of interest to you.

Preparing elements
+++++++++++++++++++

Some date elements need some pre-processing before being sent to
:meth:`~datetime.datetime.strptime`. The :meth:`.DateElement.prepare` method
takes the matching string of that element and returns a dictionary of any other
element(s) that can be used by strptime.

For instance, ``T`` is slightly different from what strptime expects, so it is
prepared into ``{"H": "HH", "M": "MM", "S": "SS"}``.
