
.. role:: python(code)
    :language: python

.. currentmodule:: filefinder

Pattern
-------

The pattern specifies the structure of the filenames relative to the root
directory. Parts that vary from file to file are indicated by **groups**,
enclosed by parenthesis and preceded by '%'.

Each group definition starts with a name, and is then followed by multiple
optional properties, separated by colons (in no particular order):


.. table::
   :widths: grid

   +--------------------+--------------------------+--------------------------------+
   |Property            |Format                    |Description                     |
   +====================+==========================+================================+
   |:ref:`Format        |``:fmt=<format string>``  |Use a python format string to   |
   |string <fmt>`       |                          |match filenames and format      |
   |                    |                          |values.                         |
   +--------------------+--------------------------+--------------------------------+
   |:ref:`Date name     |``:date=<date name>``     |Date groups with the same date  |
   |<date-groups>`      |                          |name can be managed together.   |
   +--------------------+--------------------------+--------------------------------+
   |:ref:`Boolean       |``:bool=<true>[:<false>]``|Choose between two alternatives.|
   |<bool>`             |                          |The second option (false) can be|
   |                    |                          |omitted when empty.             |
   +--------------------+--------------------------+--------------------------------+
   |:ref:`Enum          |``:enum=a|b|c|...``       |Fixed alternatives.             |
   |<enum>`             |                          |                                |
   +--------------------+--------------------------+--------------------------------+
   |:ref:`Custom        |``:rgx=<custom regex>``   |Specify a custom regular        |
   |regex <rgx>`        |                          |expression directly.            |
   |                    |                          |                                |
   +--------------------+--------------------------+--------------------------------+
   |:ref:`Optional      |``:opt``                  |Mark the group as optional.     |
   |flag <opt>`         |                          |                                |
   +--------------------+--------------------------+--------------------------------+
   |:ref:`pre-post`     |``:pre=<prefix>`` and     |Add prefix or suffix to the     |
   |                    |``:post=<suffix>``        |group.                          |
   +--------------------+--------------------------+--------------------------------+

So for instance, we can specify a filename pattern that will match an integer
padded with zeros, followed by two possible options::

   >>> "parameter_%(param:fmt=04d)_%(type:bool=foo:bar).txt"
   parameter_0012_foo.txt
   parameter_2020_bar.txt

The name can be anything (excluding colons ``:``). It will be used to refer to
that group when fixing groups or retrieving matches.

.. note::

   Groups are uniquely identified by their index in the pattern (starting at 0)
   and can share the same name. When using a name rather than an index, some
   functions may apply to all groups with the same name.

Groups are found within the pattern using the parameter
:class:`group_delimiters<.Finder>`, a tuple of the form 'prefix, start, end' (by
default ``('%', '(', ')')``). The *start* and *end* must be balanced (no
parenthesis left open for instance). The prefix can be empty. For instance:

.. code:: python

    Finder(
        "parameter_{param:fmt=04}_{Y}-{m}-{d}.txt",
        group_delimiters=('', '{', '}'),
    )

.. _group-types:

Group types
===========

There are four group types, depending on the group name and the presence of
properties ``fmt``, ``bool``, ``enum`` and ``date``.

.. tip::

    If none of these properties are specified, it will result in a format group
    accepting anything: ``%(foo)`` is equivalent to ``%(foo:fmt=s:rgx=.*?)``
    (like a glob "*" wildcard).

.. _fmt:

Format groups
+++++++++++++

A simple way to specify a group is by using a format string following the
`Format Mini Language Specification
<https://docs.python.org/3/library/string.html#formatspec>`__. This will
automatically be transformed into a regular expression.
It's easy as ``scale_%(scale:fmt=.1f)`` which will match ``scale_15.0`` or
``scale_-5.6``.

Because we know how to format a value into a string we can fix the group
directly with a value:

.. code:: python

    finder.fix(scale=15.)
    # or
    finder.make_filename(scale=2.5)

In the opposite direction, we can retrieve a value from a filename:

.. code:: python

    >>> matches = finder.find_matches('scale_2.5')
    >>> matches['scale']
    2.5  # a float

.. note::

   The 'width' and 'precision' options are not enforced. For instance, a group
   with format ``.2f`` will accept value 1.123 and will not round-off to the
   second decimal when parsing.

.. warning::

   Only s, d, f, e, and E format types are supported.

   Parsing of numbers will fail in some ambiguous (and quite unrealistic) cases
   that involve alignment padding with numbers or the minus sign. Creating a
   format object where we can't unambiguously remove the padding character is
   not allowed and will raise a :class:`~format.DangerousFormatError`.

   Similarly, for a string format (s) it can be impossible to correctly separate
   the alignment padding character (the "fill") from the actual value. Here the
   user is entrusted with making sure the format fill character is adapted to
   the expected values to parse.

.. _date-groups:

Date groups
+++++++++++

Date groups are format groups that correspond to a specific **date element**
(year, month, hour, etc). Multiple date groups with the same **date name** can
be managed as a single pseudo-group.

A group is considered a date group if its name is a registered element (see
:ref:`date-elements` for a list). The date name can be specified with
``:date=<date name>``. If a date name is specified, the group will be renamed
``<date name>__<date element>`` (with a double underscore). If omitted, the date
name defaults to "date", and the group will not be renamed.

.. table::
   :width: 75%
   :widths: auto

   +-----------------------+---------+------------------+
   |                       |  Short  | Named            |
   +=======================+=========+==================+
   |    **Definition**     | ``Y``   | ``Y:date=start`` |
   +-----------------------+---------+------------------+
   | Group name:           | ``Y``   | ``start__Y``     |
   |  (use to fix that     |         |                  |
   |  one group)           |         |                  |
   +-----------------------+---------+------------------+
   | Date name:            |``date`` | ``start``        |
   |  (use to fix all      |         |                  |
   |  related date groups) |         |                  |
   +-----------------------+---------+------------------+

Date groups can be fixed with a :mod:`datetime` object: the group will extract
the correct value from the object, and format it using the group's ``fmt``.
When fixing using the date name, all related groups will be fixed to the
correct element. For instance:

.. code:: python

    finder = Finder("AE_%(Y)%(m)%(d).txt")
    finder.fix(date=dt.date(1988, 11, 6))
    # is equivalent to
    finder.fix(Y=1988, m=11, d=6)

    finder = Finder("AE_%(Y:date=start)%(m:date=start)%(d:date=start).txt")
    finder.fix(start=dt.date(1988, 11, 6))
    # is equivalent to
    finder.fix(start__Y=1988, start__m=11, start__d=6)

If unspecified, the format string ``fmt`` and regular expression ``rgx`` will be
taken from a list of defaults. Otherwise it will behave like a format group
(*ie* giving ``fmt`` will generate a regular expression unless overridden).
There is no guarantee that the date parsing will work when using a custom format
or regular expression

See :doc:`handling_dates` for details.

.. tip::

   Creating many date groups can be a bit verbose, so the function
   :func:`.make_date_groups` helps mitigate this problem:

   .. code:: python

        >>> from filefinder import make_date_groups
        >>> make_date_groups("%Y%m%d", name="start")
        "%(Y:date=start)%(m:date=start)%(d:date=start)"

        >>> make_date_groups("%Y-%m-%d %H:%M:%S")
        "%(Y)%(m)%(d) %(H):%(M):%(S)"


.. note::

    As all default date elements have names with a single letter (``Y``, ``m``,
    ``d``, etc.), use multi-character group names to avoid being considered as
    a date group.

.. _bool:

Boolean group
+++++++++++++

A boolean group allows to easily select between two *strings*. It is specified
as ``:bool=<true>[:<false>]``.  It can be fixed with a boolean:

.. code:: python

    >>> finder = Finder("my_file_%(is_good:bool=good:bad).txt")
    >>> finder.make_filename(is_good=True)
    my_file_good.txt
    >>> finder.make_filename(is_good=False)
    my_file_bad.txt

The second option (false) can be omitted if empty. For example
``my_file%(special:bool=_special).txt`` would match both "my_file.txt" and
"my_file_special.txt". We can select only 'special' files using
:python:`finder.fix(special=True)`.


.. _enum:

Enumeration group
+++++++++++++++++

An enumeration group allows to select among a restricted list of strings. It is
specified as ``:enum=a|b|c``. It can only be fixed with a member of the
enumeration.

For instance, if we want to restrict to a given set of variables:

.. code:: python

    >>> finder = Finder("%(var:enum=SST|SSH|u|v).txt")
    >>> finder.fix(var="SST")
    >>> finder.fix(var=["SST", "SSH"])

    >>> finder.fix(var="not registered")
    KeyError

Other flags
===========

.. _opt:

Optional flag
+++++++++++++

The optional flag ``:opt`` marks the group as an optional part of the pattern.
It essentially appends ``?`` to the group regular expression.

For instance, ``A%(param:fmt=d:opt).txt`` would match "A.txt" and "A0.txt".
If the group is not present, the parsed value will be `None`. When fixed to
the value `None`, this will only match files without the group (*ie* "A.txt").
When fixed to multiple values, if (and only if) the values contain None, the
group stays optional, for instance:

.. code:: python

    >>> finder = Finder("A%(param:fmt=02d:opt).txt")
    >>> finder.fix(param=[1, 2])
    >>> finder.get_regex()
    "A(01|02)\.txt"

    >>> finder.fix(param=[1, 2, None])
    >>> finder.get_regex()
    "A(01|02)?\.txt"

An optional group does not have to be fixed when :ref:`generating a
filename <generate-filenames>`.

.. _pre-post:

Prefix and suffix
+++++++++++++++++

The prefix and suffix will be added to formatted values, as well as to the group
regex (correctly escaped). They are removed before parsing values.

It can be useful when a group is optional, for instance
``A%(idx:fmt=d:pre=_:opt).txt`` would match "A.txt" and "A_0.txt", and correctly
parse the value as an integer when present.

.. _rgx:

Custom regex
++++++++++++

One can directly specify the regular expression to use. This will supersede the
regex generated by default (from a date element or format string for instance).
For example::

  idx_%(idx:rgx=\d+?)

.. important::

   Finder relies on the indices of matching groups. There must be as many groups
   in the pattern as matching groups in the final regular expression. Therefore
   only use non-capturing groups ``(?:...)``.

Regex outside groups
====================

By default, special characters (``()[]{}?*+-|^$\\.&~# \t\n\r\v\f``) outside of
groups are escaped, and thus not interpreted as a regular expression. To use
regular expressions outside of groups, it is necessary to set
:attr:`~.Finder.regex_outside_groups` to True (as a property or when creating
the Finder).

.. note::

   When using regex outside groups,
   :func:`Finder.make_filename<finder.Finder.make_filename>` won't work.
