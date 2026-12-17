"""Test date related functions."""

import calendar
import datetime as dt
import logging
import platform
from zoneinfo import ZoneInfo

import pytest
from _pytest.logging import LogCaptureFixture
from hypothesis import given
from hypothesis import strategies as st
from lib import EXAMPLE_DATE, EXAMPLE_DATE_VALUES, Drawer, assert_log_record

from filefinder.date_elements import (
    DATE_ELEMENTS,
    DateElement,
    datetime_to_str,
    datetime_to_value,
)
from filefinder.dates import DateParser, _has_all_keys, _has_any_keys
from filefinder.group import Group
from filefinder.matches import GroupMatch


def st_tzinfo() -> st.SearchStrategy[dt.timezone]:
    @st.composite
    def strat(draw: Drawer) -> dt.timezone:
        neg = draw(st.booleans())

        args = {
            "hours": draw(st.integers(0, 23)),
            "minutes": draw(st.integers(0, 59)),
            "seconds": draw(st.one_of(st.none(), st.integers(0, 59))),
            "microseconds": draw(st.one_of(st.none(), st.integers(0, 999999))),
        }
        args = {k: v for k, v in args.items() if v is not None}
        delta = dt.timedelta(**args)  # type: ignore[arg-type]
        if neg:
            delta = -delta

        return dt.timezone(delta)

    return strat()


def fix_year_windows(date: dt.datetime) -> dt.datetime:
    """Windows does not support timestamps outside of 1970-2038."""
    if platform.system() == "Windows":
        year, month, day = date.year, date.month, date.day
        year = min(max(year, 1970), 2038)
        day = min(day, calendar.monthrange(year, month)[1])
        date = date.replace(year=year, day=day)

    return date


@pytest.mark.parametrize(
    "d,keys,expected_any,expected_all",
    [
        ({"a": 0, "b": 1}, ["a"], True, True),
        ({"a": 0, "b": 1}, ["a", "c"], True, False),
        ({"a": 0, "b": 1}, ["c", "d"], False, False),
        ({"a": 0, "b": 1}, ["a", "b"], True, True),
        ({"a": 0, "b": 1}, ["a", "b", "c"], True, False),
        ({0: "a", 1: "b", "c": 3}, (0, 1, "c"), True, True),
        ({0: "a", 1: "b", "c": 3}, (2, 3), False, False),
    ],
)
def test_has_any_or_all_keys(
    d: dict, keys: list, expected_any: bool, expected_all: bool
) -> None:
    assert _has_any_keys(d, keys) == expected_any
    assert _has_all_keys(d, keys) == expected_all


class TestDatetimeToStr:
    def test_manual(self) -> None:
        date = dt.datetime(2026, 2, 3, 14, 34, 6, 654, tzinfo=ZoneInfo("Etc/GMT+1"))

        assert datetime_to_str(date, "a") == calendar.day_abbr[1]
        assert datetime_to_str(date, "A") == calendar.day_name[1]
        assert datetime_to_str(date, "b") == calendar.month_abbr[2]
        assert datetime_to_str(date, "B") == calendar.month_name[2]
        assert datetime_to_str(date, "d") == "03"
        assert datetime_to_str(date, "f") == "000654"
        assert datetime_to_str(date, "F") == "2026-02-03"
        assert datetime_to_str(date, "H") == "14"
        assert datetime_to_str(date, "I") == "02"
        assert datetime_to_str(date, "j") == "034"
        assert datetime_to_str(date, "m") == "02"
        assert datetime_to_str(date, "M") == "34"
        assert datetime_to_str(date, "p") == "PM"
        assert datetime_to_str(date, "P") == "pm"
        assert datetime_to_str(date, "s") == "1770132846.000654"
        assert datetime_to_str(date, "S") == "06"
        assert datetime_to_str(date, "T") == "143406"
        assert datetime_to_str(date, "u") == "2"
        assert datetime_to_str(date, "U") == "05"
        assert datetime_to_str(date, "w") == "2"
        assert datetime_to_str(date, "W") == "05"
        assert datetime_to_str(date, "x") == "20260203"
        assert datetime_to_str(date, "Y") == "2026"
        assert datetime_to_str(date, "z") == "-0100"

    def test_bad(self) -> None:
        with pytest.raises(KeyError):
            datetime_to_str(dt.datetime(2000, 1, 1), "NOT_A_KEY")

        for elt in DATE_ELEMENTS.values():
            if elt.is_time():
                with pytest.raises(TypeError):
                    elt.datetime_to_str(dt.date(2000, 1, 1))

    def test_naive(self) -> None:
        date = dt.datetime(2026, 2, 3, 14, 34, 6)
        assert datetime_to_str(date, "F") == "2026-02-03"
        assert datetime_to_str(date, "H") == "14"
        assert datetime_to_str(date, "I") == "02"
        assert datetime_to_str(date, "p") == "PM"
        assert datetime_to_str(date, "P") == "pm"
        assert datetime_to_str(date, "s") == "1770129246.000000"
        assert datetime_to_str(date, "T") == "143406"
        assert datetime_to_str(date, "z") == "+0000"


class TestDatetimeToValue:
    def test_manual(self) -> None:
        date = dt.datetime(2026, 2, 3, 14, 34, 6, 654, tzinfo=ZoneInfo("Etc/GMT+1"))
        assert datetime_to_value(date, "a") == calendar.day_abbr[1]
        assert datetime_to_value(date, "A") == calendar.day_name[1]
        assert datetime_to_value(date, "b") == calendar.month_abbr[2]
        assert datetime_to_value(date, "B") == calendar.month_name[2]
        assert datetime_to_value(date, "d") == 3
        assert datetime_to_value(date, "f") == 654
        assert datetime_to_value(date, "F") == "2026-02-03"
        assert datetime_to_value(date, "H") == 14
        assert datetime_to_value(date, "I") == 2
        assert datetime_to_value(date, "j") == 34
        assert datetime_to_value(date, "m") == 2
        assert datetime_to_value(date, "M") == 34
        assert datetime_to_value(date, "p") == "PM"
        assert datetime_to_value(date, "P") == "pm"
        assert datetime_to_value(date, "s") == 1770132846.000654
        assert datetime_to_value(date, "S") == 6
        assert datetime_to_value(date, "T") == "143406"
        assert datetime_to_value(date, "u") == 2
        assert datetime_to_value(date, "U") == 5
        assert datetime_to_value(date, "w") == 2
        assert datetime_to_value(date, "W") == 5
        assert datetime_to_value(date, "x") == "20260203"
        assert datetime_to_value(date, "Y") == 2026
        assert datetime_to_value(date, "z") == "-0100"

    def test_bad(self) -> None:
        with pytest.raises(KeyError):
            datetime_to_value(dt.datetime(2000, 1, 1), "NOT_A_KEY")

        for elt in DATE_ELEMENTS.values():
            if elt.is_time():
                with pytest.raises(TypeError, match=r"^Element '[^']+' needs a"):
                    elt.datetime_to_value(dt.date(2000, 1, 1))

    @pytest.mark.parametrize(
        "z,z_str",
        [
            (dt.UTC, "+0000"),
            (dt.timezone(dt.timedelta(hours=2, minutes=30)), "+0230"),
            (dt.timezone(dt.timedelta(hours=2, minutes=30, seconds=10)), "+023010"),
            (
                dt.timezone(dt.timedelta(minutes=30, seconds=10, microseconds=15)),
                "+003010.000015",
            ),
            ("+0100", "+0100"),
        ],
    )
    def test_timezone_format(self, z: dt.timezone, z_str: str) -> None:
        """Timezone can be given a timezone object."""
        elt = DATE_ELEMENTS["z"]
        assert elt.format(z) == z_str

    @given(date=st.datetimes(timezones=st.timezones()))
    def test_hypothesis(self, date: dt.datetime) -> None:
        assert datetime_to_value(date, "Y") == date.year
        assert datetime_to_value(date, "m") == date.month
        assert datetime_to_value(date, "d") == date.day
        assert datetime_to_value(date, "j") == int(date.strftime("%j"))

        assert datetime_to_value(date, "H") == date.hour
        assert datetime_to_value(date, "M") == date.minute
        assert datetime_to_value(date, "S") == date.second
        assert datetime_to_value(date, "f") == date.microsecond
        assert datetime_to_value(date, "s") == date.timestamp()

        assert datetime_to_value(date, "u") == date.weekday() + 1
        assert datetime_to_value(date, "U") == int(date.strftime("%U"))
        assert datetime_to_value(date, "w") == int(date.strftime("%w"))
        assert datetime_to_value(date, "W") == int(date.strftime("%W"))

    def test_naive(self) -> None:
        date = dt.datetime(2026, 2, 3, 14, 34, 6)
        assert datetime_to_value(date, "d") == 3
        assert datetime_to_value(date, "F") == "2026-02-03"
        assert datetime_to_value(date, "H") == 14
        assert datetime_to_value(date, "I") == 2
        assert datetime_to_value(date, "j") == 34
        assert datetime_to_value(date, "m") == 2
        assert datetime_to_value(date, "M") == 34
        assert datetime_to_value(date, "p") == "PM"
        assert datetime_to_value(date, "P") == "pm"
        assert datetime_to_value(date, "s") == 1770129246.000000
        assert datetime_to_value(date, "S") == 6
        assert datetime_to_value(date, "T") == "143406"
        assert datetime_to_value(date, "z") == "+0000"

        with pytest.raises(KeyError):
            datetime_to_value(date, "NOT_A_KEY")


def test_element_repr() -> None:
    for elt in DATE_ELEMENTS.values():
        assert str(elt) == f"DateElement[{elt.key}]"


class TestDateParser:
    def test_default_elements_default(self) -> None:
        parser = DateParser([])
        assert parser.default_elements == {
            "Y": "1970",
            "m": "01",
            "d": "01",
            "H": "00",
            "M": "00",
            "S": "00",
            "f": "000000",
        }

    def test_default_elements_date(self) -> None:
        parser = DateParser([], default_date=dt.date(2026, 5, 14))
        assert parser.default_elements == {
            "Y": "2026",
            "m": "05",
            "d": "14",
            "H": "00",
            "M": "00",
            "S": "00",
            "f": "000000",
        }

    def test_default_elements_datetime(self) -> None:
        expected = {elt: EXAMPLE_DATE_VALUES[elt][1] for elt in "YmdHMSfz"}
        parser = DateParser([], default_date=EXAMPLE_DATE)
        assert parser.default_elements == expected

        # naive
        expected.pop("z")
        parser = DateParser([], default_date=EXAMPLE_DATE.replace(tzinfo=None))
        assert parser.default_elements == expected

    def test_default_elements_mapping(self) -> None:
        # replace existing, add new, and defaultdefault are still there
        # elements are correctly formatted if not string
        default = {"Y": "2026", "d": "5", "H": 6, "W": 8, "p": "AM"}
        expected = {
            "Y": "2026",
            "m": "01",
            "d": "5",
            "H": "06",
            "M": "00",
            "S": "00",
            "f": "000000",
            "W": "08",
            "p": "AM",
        }
        parser = DateParser([], default_date=default)
        assert parser.default_elements == expected

    @given(date=st.dates())
    def test_prepare_F(self, date: dt.date) -> None:  # noqa: N802
        elt = DATE_ELEMENTS["F"]
        s = elt.datetime_to_str(date)

        elements = {
            "Y": f"{date.year:04d}",
            "m": f"{date.month:02d}",
            "d": f"{date.day:02d}",
        }
        assert elt.prepare(s) == elements

    @pytest.mark.parametrize("s", ["20261214", "2026-1214", "2026_12_14"])
    def test_prepare_F_bad(self, s: str) -> None:  # noqa: N802
        elt = DATE_ELEMENTS["F"]
        with pytest.raises(ValueError, match=r"^Could not parse"):
            elt.prepare(s)

    @given(date=st.dates())
    def test_prepare_x(self, date: dt.date) -> None:
        elt = DATE_ELEMENTS["x"]
        s = elt.datetime_to_str(date)

        elements = {
            "Y": f"{date.year:04d}",
            "m": f"{date.month:02d}",
            "d": f"{date.day:02d}",
        }
        assert elt.prepare(s) == elements

    @pytest.mark.parametrize("s", ["2026-12-14", "1214"])
    def test_prepare_x_bad(self, s: str) -> None:
        elt = DATE_ELEMENTS["x"]
        with pytest.raises(ValueError, match=r"^Could not parse"):
            elt.prepare(s)

    @given(time=st.times())
    def test_prepare_T(self, time: dt.time) -> None:  # noqa: N802
        elt = DATE_ELEMENTS["T"]
        s = f"{time.hour:02d}{time.minute:02d}{time.second:02d}"

        elements = {
            "H": f"{time.hour:02d}",
            "M": f"{time.minute:02d}",
            "S": f"{time.second:02d}",
        }
        assert elt.prepare(s) == elements

    @pytest.mark.parametrize("s", ["1:34:5", "1234", "12345", "12:34:56"])
    def test_prepare_T_bad(self, s: str) -> None:  # noqa: N802
        elt = DATE_ELEMENTS["T"]
        with pytest.raises(ValueError, match=r"^Could not parse"):
            elt.prepare(s)

    @given(s=st.sampled_from(["am", "pm"]))
    def test_prepare_P(self, s: str) -> None:  # noqa: N802
        elt = DATE_ELEMENTS["P"]

        elements = {"p": s.upper()}
        assert elt.prepare(s) == elements

    @given(tz=st.one_of([st.timezones(), st_tzinfo()]))
    def test_parse_z(self, tz: dt.timezone) -> None:
        date = dt.datetime(2000, 1, 1, tzinfo=tz)
        tz_str = datetime_to_str(date, "z")

        # Need this to convert from zoneinfo.ZoneInfo to datetime.timezone
        tz_delta = tz.utcoffset(date)
        if tz_delta is None:
            tz_delta = dt.timedelta()

        parser = DateParser([])
        assert parser.parse_z({"z": tz_str}) == dt.timezone(tz_delta)

    @given(
        date=st.datetimes(
            min_value=dt.datetime(1800, 1, 1), max_value=dt.datetime(2200, 1, 1)
        ),
        tz=st.one_of(st.none(), st_tzinfo()),
    )
    def test_parse_s(self, date: dt.datetime, tz: dt.timezone | None) -> None:
        # convert to timedelta based, otherwise comparison will fail
        if tz is not None:
            tz = dt.timezone(tz.utcoffset(date))

        date = date.replace(tzinfo=tz)
        date = fix_year_windows(date)

        ts_str = datetime_to_str(date, "s")
        parser = DateParser([])

        assert parser.parse_s(ts_str, tz) == date

    @pytest.mark.parametrize(
        "date,elements",
        [
            (dt.datetime(2026, 12, 16), "Ymd"),
            (dt.datetime(2026, 12, 16), "YmdY"),
            (dt.datetime(2026, 12, 16), "YuU"),
            (dt.datetime(2026, 12, 16), "Ymdu"),
            (dt.datetime(2026, 12, 16), "YwW"),
            (dt.datetime(2026, 12, 16, 14, 3), "YmdHM"),
            (dt.datetime(2026, 12, 16, 14, 3), "FIpM"),
            (dt.datetime(2026, 12, 16, 14, 3), "FIHM"),
            (dt.datetime(2026, 12, 16, 14, 3, 20, 456), "xTf"),
            (dt.datetime(2026, 12, 16, 14, 3, 20, 456), "s"),
        ],
    )
    def test_parse_manual(self, date: dt.datetime, elements: str) -> None:
        matches = [
            GroupMatch(Group.from_string(name), datetime_to_str(date, name))
            for name in elements
        ]
        assert DateParser(matches).parse() == date

    @given(date=st.datetimes(), tzinfo=st.one_of(st.timezones(), st_tzinfo()))
    def test_parse_basic_elements(self, date: dt.datetime, tzinfo: dt.timezone) -> None:
        """Parse using basic elements."""
        # convert to timedelta based, otherwise comparison will fail
        tzdelta = tzinfo.utcoffset(date)

        date = fix_year_windows(date)

        if not 1800 < date.year < 2200:
            # timestamp breaks at the microsecond level
            date = date.replace(microsecond=0)
            tzdelta -= dt.timedelta(microseconds=tzdelta.microseconds)

        date = date.replace(tzinfo=dt.timezone(tzdelta))

        matches = [
            GroupMatch(Group.from_string(name), datetime_to_str(date, name))
            for name in "YmdHMSfz"
        ]
        assert DateParser(matches).parse() == date

    @given(
        date=st.dates(),
        weekday_elt=st.sampled_from("aAuw"),
        weeknum_elt=st.sampled_from("UW"),
    )
    def test_parse_weekdaynumber(
        self, date: dt.date, weekday_elt: str, weeknum_elt: str
    ) -> None:
        gm_year = GroupMatch(Group.from_string("Y"), datetime_to_str(date, "Y"))
        gm_weekday = GroupMatch(
            Group.from_string(weekday_elt), datetime_to_str(date, weekday_elt)
        )
        gm_weeknum = GroupMatch(
            Group.from_string(weeknum_elt), datetime_to_str(date, weeknum_elt)
        )

        # Full
        assert DateParser([gm_year, gm_weekday, gm_weeknum]).parse().date() == date

        # Missing one
        with pytest.raises(ValueError):
            DateParser([gm_year, gm_weekday]).parse()
        with pytest.raises(ValueError):
            DateParser([gm_year, gm_weeknum]).parse()

        # Missing one - with default
        parser = DateParser(
            [gm_year, gm_weekday],
            default_date={weeknum_elt: datetime_to_value(date, weeknum_elt)},
        )
        assert parser.parse().date() == date

        parser = DateParser(
            [gm_year, gm_weeknum],
            default_date={weekday_elt: datetime_to_value(date, weekday_elt)},
        )
        assert parser.parse().date() == date

        # Missing one - other match is used
        matches = [
            gm_year,
            GroupMatch(Group.from_string(weeknum_elt), "42"),  # should be ignored
            GroupMatch(Group.from_string("j"), datetime_to_str(date, "j")),
        ]
        parser = DateParser(matches)
        assert parser.parse().date() == date

    @given(hour=st.integers(0, 23))
    def test_parse_hour12(self, hour: int) -> None:
        date = dt.datetime(1970, 1, 1, hour, 0, 0)
        gm_hour = GroupMatch(Group.from_string("I"), datetime_to_str(date, "I"))
        gm_ampm = GroupMatch(Group.from_string("p"), datetime_to_str(date, "p"))

        # Full
        assert DateParser([gm_hour, gm_ampm]).parse() == date

        # Missing one
        with pytest.raises(ValueError):
            DateParser([gm_hour]).parse()
        with pytest.raises(ValueError):
            DateParser([gm_ampm]).parse()

        # Missing one - with default
        parser = DateParser(
            [gm_hour],
            default_date={"p": datetime_to_value(date, "p")},
        )
        assert parser.parse() == date

        # Missing one - other match is used
        matches = [
            GroupMatch(Group.from_string("I"), "05"),  # should be ignored
            GroupMatch(Group.from_string("H"), datetime_to_str(date, "H")),
        ]
        parser = DateParser(matches)
        assert parser.parse() == date

    @given(
        date=st.datetimes(
            min_value=dt.datetime(1800, 1, 1),
            max_value=dt.datetime(2200, 1, 1),
            timezones=st.one_of(st.timezones(), st_tzinfo()),
        ),
        default_date=st.datetimes(timezones=st.one_of(st.none(), st_tzinfo())),
        elements=st.lists(st.sampled_from(list(DATE_ELEMENTS.keys())), min_size=1),
    )
    def test_parse_with_default(
        self, date: dt.datetime, default_date: dt.datetime, elements: list[str]
    ) -> None:

        has_ampm = len(set("pP") & set(elements)) > 0
        has_hour12 = "I" in elements
        has_weekday = len(set("aAuw") & set(elements)) > 0
        has_weeknum = len(set("UW") & set(elements)) > 0
        has_month = len(set("bBmjFxs") & set(elements)) > 0
        has_day = len(set("djFxs") & set(elements)) > 0
        has_hour = "H" in elements

        if has_weekday != has_weeknum and (not has_month or not has_day):
            if not has_weekday:
                elements.append("u")
            if not has_weeknum:
                elements.append("U")

        if has_hour12 != has_ampm and not has_hour:
            if not has_hour12:
                elements.append("I")
            if not has_ampm:
                elements.append("p")

        if "s" in elements:
            date = fix_year_windows(date)
            default_date = fix_year_windows(default_date)

        date_ref_elements = {
            attr: getattr(default_date, attr)
            for attr in [
                "year",
                "month",
                "day",
                "hour",
                "minute",
                "second",
                "microsecond",
                "tzinfo",
            ]
        }

        for attr in DATE_ELEMENTS.all_contains(elements):
            date_ref_elements[attr] = getattr(date, attr)

        # Combination of date and default_date could result in `day` being outside of
        # the valid range of the month. This is difficult to predict, so we cap at 28
        date_ref_elements["day"] = min(28, date_ref_elements["day"])
        default_date = default_date.replace(day=min(28, default_date.day))

        date_ref = dt.datetime(**date_ref_elements)

        # convert to timedelta based, otherwise comparison will fail
        tzinfo = date_ref.tzinfo
        if tzinfo is not None:
            tzdelta = tzinfo.utcoffset(date_ref)
            assert tzdelta is not None
            date_ref = date_ref.replace(tzinfo=dt.timezone(tzdelta))

        matches = [
            GroupMatch(Group.from_string(element), datetime_to_str(date_ref, element))
            for element in elements
        ]

        parser = DateParser(matches, default_date=default_date)
        parsed = parser.parse()
        assert parsed == date_ref

    def test_not_parsable_element(self) -> None:
        # Test not safe to run in parallel!

        class UnparsableElement(DateElement):
            key = "k"
            regex = ""
            fmt = "s"
            parsable = False

        gm_m = GroupMatch(Group.from_string("m"), "05")
        gm_k = GroupMatch(Group.from_string("k"), "unparsable")
        parser = DateParser([gm_m, gm_k])
        assert parser.elements == {"m": "05"}

        parser = DateParser([])

        DATE_ELEMENTS.pop("k")
        assert "k" not in DATE_ELEMENTS

    def test_not_date_group(self) -> None:
        matches = [
            GroupMatch(Group.from_string("Y"), "2000"),
            GroupMatch(Group.from_string("not_a_date_group:fmt=d"), "5"),
        ]
        with pytest.raises(ValueError, match=r"is not a date group."):
            DateParser(matches).parse()

    def test_duplicate_groups(self) -> None:
        """Different groups for the same element have different values."""

        matches = [
            GroupMatch(Group.from_string("Y"), "2000"),
            GroupMatch(Group.from_string("m"), "05"),
            GroupMatch(Group.from_string("Y"), "2010"),
        ]
        with pytest.raises(ValueError):
            DateParser(matches).parse()

    def test_log(self, caplog: LogCaptureFixture) -> None:
        caplog.set_level(logging.DEBUG)

        date = dt.datetime(2026, 12, 2)
        matches = [
            GroupMatch(Group.from_string(name), datetime_to_str(date, name))
            for name in "Ymd"
        ]
        parser = DateParser(matches)

        elements = str({"Y": "2026", "m": "12", "d": "02"})
        def_elements = str(
            {
                "Y": "1970",
                "m": "01",
                "d": "01",
                "H": "00",
                "M": "00",
                "S": "00",
                "f": "000000",
            }
        )
        assert_log_record(
            caplog,
            f"^Parsing from elements {elements} and default elements {def_elements}",
            "DEBUG",
        )

        caplog.clear()
        parser.parse()
        assert_log_record(
            caplog,
            r"^Parsing date '2026_12_02_00_00_00_000000' \(%Y_%m_%d_%H_%M_%S_%f\)",
            "DEBUG",
        )
