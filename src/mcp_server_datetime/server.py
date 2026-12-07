"""MCP server: current date/time, calendar facts, working days and public holidays."""

from __future__ import annotations

import argparse
import os
from datetime import datetime as DateTime
from typing import Annotated, Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from . import __version__
from . import timecalc as tc

# Every tool is a local, deterministic computation: read-only and closed-world.
# DATETIME_READ_ONLY is accepted for mcprack uniformity; there is nothing to hide.
READ_ONLY_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
)

mcp = FastMCP(
    "mcp-server-datetime",
    version=__version__,
    instructions=(
        "Orientation in time for agents. Call get_current_datetime first whenever a task depends on "
        "'today', 'now', overdue items or deadlines; never guess the date. Use get_date_info, "
        "date_difference and shift_date for calendar arithmetic including weekends and public "
        "holidays (default country and time zone come from the server configuration)."
    ),
)

Country = Annotated[
    str | None,
    Field(description="ISO 3166-1 alpha-2 country for public holidays, e.g. CZ (default: server setting)", max_length=8),
]


def _now(tz: Any) -> DateTime:
    """Current time in the zone; patched in tests."""
    return DateTime.now(tz)


def _guard(func):
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except tc.DateTimeError as exc:
            raise ToolError(str(exc)) from None

    wrapper.__name__ = func.__name__
    wrapper.__doc__ = func.__doc__
    wrapper.__annotations__ = func.__annotations__
    wrapper.__wrapped__ = func
    return wrapper


@mcp.tool(
    title="Get Current Date and Time",
    description=(
        "Return the current date and time: ISO 8601, weekday, ISO week, day of year, UTC offset, DST, "
        "unix timestamp, and whether today is a working day or a public holiday."
    ),
    annotations=READ_ONLY_ANNOTATIONS,
)
@_guard
def get_current_datetime(
    timezone: Annotated[str | None, Field(description="IANA time zone, e.g. Europe/Prague or UTC (default: server setting)", max_length=64)] = None,
    country: Country = None,
) -> dict[str, Any]:
    moment = _now(tc.zone(timezone))
    code = tc.country_code(country)
    return tc.moment_info(moment, code) | tc.neighbours(moment.date(), code)


@mcp.tool(
    title="Get Date Information",
    description="Describe a calendar day: weekday, ISO week, holiday, working day, previous and next working day.",
    annotations=READ_ONLY_ANNOTATIONS,
)
@_guard
def get_date_info(
    date: Annotated[str, Field(description="Day as YYYY-MM-DD", min_length=10, max_length=32)],
    country: Country = None,
) -> dict[str, Any]:
    day = tc.parse_date(date)
    code = tc.country_code(country)
    return tc.day_info(day, code) | tc.neighbours(day, code)


@mcp.tool(
    title="Date Difference",
    description=(
        "Count calendar days, weeks and working days between two dates. The result is negative "
        "when end is before start; use it to tell how many days an item is overdue or remains."
    ),
    annotations=READ_ONLY_ANNOTATIONS,
)
@_guard
def date_difference(
    start: Annotated[str, Field(description="First day as YYYY-MM-DD", min_length=10, max_length=32)],
    end: Annotated[str, Field(description="Second day as YYYY-MM-DD", min_length=10, max_length=32)],
    country: Country = None,
) -> dict[str, Any]:
    return tc.difference(tc.parse_date(start), tc.parse_date(end), tc.country_code(country))


@mcp.tool(
    title="Shift Date",
    description=(
        "Add or subtract months, weeks, days and then working days (skipping weekends and public "
        "holidays) to a date. Negative values go back in time."
    ),
    annotations=READ_ONLY_ANNOTATIONS,
)
@_guard
def shift_date(
    date: Annotated[str, Field(description="Start day as YYYY-MM-DD", min_length=10, max_length=32)],
    days: Annotated[int, Field(description="Calendar days to add (negative to subtract)", ge=-tc.MAX_DAYS, le=tc.MAX_DAYS)] = 0,
    weeks: Annotated[int, Field(description="Weeks to add (negative to subtract)", ge=-5200, le=5200)] = 0,
    months: Annotated[int, Field(description="Months to add; the day is clamped to the month's end", ge=-tc.MAX_MONTHS, le=tc.MAX_MONTHS)] = 0,
    working_days: Annotated[int, Field(description="Working days to add after the other shifts", ge=-tc.MAX_WORKING_DAYS, le=tc.MAX_WORKING_DAYS)] = 0,
    country: Country = None,
) -> dict[str, Any]:
    code = tc.country_code(country)
    result = tc.shift(tc.parse_date(date), days, weeks, months, working_days, code)
    return {"from": tc.parse_date(date).isoformat()} | tc.day_info(result, code)


@mcp.tool(
    title="Convert Time Zone",
    description="Convert a date-time to another IANA time zone.",
    annotations=READ_ONLY_ANNOTATIONS,
)
@_guard
def convert_timezone(
    datetime: Annotated[str, Field(description="ISO 8601 date-time; an included offset wins over from_timezone", min_length=10, max_length=40)],
    to_timezone: Annotated[str, Field(description="Target IANA time zone, e.g. America/New_York", max_length=64)],
    from_timezone: Annotated[str | None, Field(description="Zone of a date-time without offset (default: server setting)", max_length=64)] = None,
) -> dict[str, Any]:
    source = tc.parse_datetime(datetime, from_timezone)
    target = source.astimezone(tc.zone(to_timezone))
    offset = target.utcoffset()
    return {
        "source": source.isoformat(timespec="seconds"),
        "result": target.isoformat(timespec="seconds"),
        "timezone": str(target.tzinfo),
        "utc_offset": tc._offset(offset) if offset is not None else "+00:00",
        "is_dst": bool(target.dst()),
    }


@mcp.tool(
    title="List Public Holidays",
    description="List the public holidays of a year for a country.",
    annotations=READ_ONLY_ANNOTATIONS,
)
@_guard
def list_holidays(
    year: Annotated[int, Field(description="Year, 1900-2100", ge=tc.MIN_YEAR, le=tc.MAX_YEAR)],
    country: Country = None,
) -> list[dict[str, str]]:
    return tc.holiday_list(year, tc.country_code(country))


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="mcp-server-datetime",
        description="MCP server for current date/time, working days and public holidays (stdio). "
        "Configure with DATETIME_TIMEZONE (default Europe/Prague), DATETIME_COUNTRY (default CZ) "
        "and DATETIME_LOCALE (cs or en).",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.parse_args()
    mcp.run(transport=os.environ.get("DATETIME_TRANSPORT", "stdio"))


if __name__ == "__main__":
    main()
