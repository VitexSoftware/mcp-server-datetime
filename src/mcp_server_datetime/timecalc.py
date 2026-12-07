"""Pure date/time logic of mcp-server-datetime (no MCP, no I/O)."""

from __future__ import annotations

import calendar
import os
from datetime import date as Date
from datetime import datetime as DateTime
from datetime import timedelta, timezone
from functools import lru_cache
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

import holidays

MIN_YEAR = 1900
MAX_YEAR = 2100
MAX_DAYS = 36500
MAX_MONTHS = 1200
MAX_WORKING_DAYS = 10000

WEEKDAYS = {
    "cs": ["pondělí", "úterý", "středa", "čtvrtek", "pátek", "sobota", "neděle"],
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
}
MONTHS = {
    "cs": ["leden", "únor", "březen", "duben", "květen", "červen", "červenec", "srpen",
           "září", "říjen", "listopad", "prosinec"],
    "en": list(calendar.month_name)[1:],
}


class DateTimeError(ValueError):
    """Invalid input; the message is safe to show to the agent."""


def default_timezone() -> str:
    return os.environ.get("DATETIME_TIMEZONE", "Europe/Prague") or "Europe/Prague"


def default_country() -> str:
    return (os.environ.get("DATETIME_COUNTRY", "CZ") or "CZ").upper()


def locale() -> str:
    value = (os.environ.get("DATETIME_LOCALE", "cs") or "cs").lower()
    return value if value in WEEKDAYS else "en"


def zone(name: str | None) -> ZoneInfo:
    name = (name or default_timezone()).strip()
    if len(name) > 64 or name not in _zones():
        raise DateTimeError(f"Unknown IANA time zone '{name[:64]}', e.g. Europe/Prague or UTC.")
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise DateTimeError(f"Unknown IANA time zone '{name}'.") from None


@lru_cache(maxsize=1)
def _zones() -> frozenset[str]:
    return frozenset(available_timezones()) | {"UTC"}


def country_code(code: str | None) -> str:
    code = (code or default_country()).strip().upper()
    if code not in holidays.list_supported_countries():
        raise DateTimeError(f"Unsupported country code '{code[:8]}' for public holidays (ISO 3166-1 alpha-2, e.g. CZ).")
    return code


@lru_cache(maxsize=64)
def _holidays(code: str, year: int, lang: str) -> dict[Date, str]:
    try:
        table = holidays.country_holidays(code, years=year, language=lang)
    except NotImplementedError:
        table = holidays.country_holidays(code, years=year)
    return dict(table.items())


def holiday_name(day: Date, code: str) -> str | None:
    return _holidays(code, day.year, locale()).get(day)


def is_working_day(day: Date, code: str) -> bool:
    return day.weekday() < 5 and holiday_name(day, code) is None


def parse_date(value: str) -> Date:
    value = (value or "").strip()
    try:
        day = Date.fromisoformat(value[:10]) if len(value) >= 10 else Date.fromisoformat(value)
    except ValueError:
        raise DateTimeError(f"Invalid date '{value[:40]}', expected YYYY-MM-DD.") from None
    check_year(day.year)
    return day


def parse_datetime(value: str, tz_name: str | None) -> DateTime:
    value = (value or "").strip()
    try:
        moment = DateTime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise DateTimeError(f"Invalid date-time '{value[:40]}', expected ISO 8601 (YYYY-MM-DDTHH:MM[:SS][+HH:MM]).") from None
    check_year(moment.year)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=zone(tz_name))
    return moment


def check_year(year: int) -> None:
    if not MIN_YEAR <= year <= MAX_YEAR:
        raise DateTimeError(f"Year must be between {MIN_YEAR} and {MAX_YEAR}.")


def _step_working(day: Date, step: int, code: str) -> Date:
    day += timedelta(days=step)
    while not is_working_day(day, code):
        day += timedelta(days=step)
    check_year(day.year)
    return day


def day_info(day: Date, code: str) -> dict[str, Any]:
    lang = locale()
    iso = day.isocalendar()
    name = holiday_name(day, code)
    return {
        "date": day.isoformat(),
        "weekday": WEEKDAYS[lang][day.weekday()],
        "weekday_number": day.isoweekday(),
        "month": MONTHS[lang][day.month - 1],
        "iso_week": iso.week,
        "iso_year": iso.year,
        "day_of_year": day.timetuple().tm_yday,
        "quarter": (day.month - 1) // 3 + 1,
        "days_in_month": calendar.monthrange(day.year, day.month)[1],
        "is_weekend": day.weekday() >= 5,
        "is_holiday": name is not None,
        "holiday_name": name,
        "is_working_day": day.weekday() < 5 and name is None,
        "country": code,
    }


def moment_info(moment: DateTime, code: str) -> dict[str, Any]:
    offset = moment.utcoffset() or timedelta(0)
    info = {
        "iso": moment.isoformat(timespec="seconds"),
        "time": moment.strftime("%H:%M:%S"),
        "timezone": str(moment.tzinfo),
        "utc_offset": _offset(offset),
        "is_dst": bool(moment.dst()),
        "unix_timestamp": int(moment.timestamp()),
        "utc": moment.astimezone(timezone.utc).isoformat(timespec="seconds"),
    }
    return info | day_info(moment.date(), code)


def _offset(delta: timedelta) -> str:
    minutes = int(delta.total_seconds() // 60)
    sign = "+" if minutes >= 0 else "-"
    return f"{sign}{abs(minutes) // 60:02d}:{abs(minutes) % 60:02d}"


def neighbours(day: Date, code: str) -> dict[str, str]:
    return {
        "previous_working_day": _step_working(day, -1, code).isoformat(),
        "next_working_day": _step_working(day, 1, code).isoformat(),
    }


def difference(start: Date, end: Date, code: str) -> dict[str, Any]:
    days = (end - start).days
    if abs(days) > MAX_DAYS:
        raise DateTimeError(f"The range may span at most {MAX_DAYS} days.")
    sign = 1 if days >= 0 else -1
    low, high = (start, end) if sign > 0 else (end, start)
    working = sum(1 for n in range(1, (high - low).days + 1) if is_working_day(low + timedelta(days=n), code))
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "days": days,
        "weeks": round(days / 7, 2),
        "working_days": sign * working,
        "country": code,
        "note": "working_days counts working days after start up to and including end",
    }


def shift(day: Date, days: int, weeks: int, months: int, working_days: int, code: str) -> Date:
    if abs(days) + 7 * abs(weeks) > MAX_DAYS or abs(months) > MAX_MONTHS or abs(working_days) > MAX_WORKING_DAYS:
        raise DateTimeError("Shift is too large.")
    if months:
        index = day.year * 12 + day.month - 1 + months
        year, month = divmod(index, 12)
        check_year(year)
        day = day.replace(year=year, month=month + 1, day=min(day.day, calendar.monthrange(year, month + 1)[1]))
    try:
        day += timedelta(days=days + 7 * weeks)
    except OverflowError:
        raise DateTimeError("Shift is too large.") from None
    check_year(day.year)
    step = 1 if working_days > 0 else -1
    for _ in range(abs(working_days)):
        day = _step_working(day, step, code)
    return day


def holiday_list(year: int, code: str) -> list[dict[str, str]]:
    check_year(year)
    lang = locale()
    return [
        {"date": d.isoformat(), "weekday": WEEKDAYS[lang][d.weekday()], "name": name}
        for d, name in sorted(_holidays(code, year, lang).items())
    ]
