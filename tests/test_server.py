import json
import pathlib
import re
from datetime import datetime as DateTime

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from mcp_server_datetime import server

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOLS = {"get_current_datetime", "get_date_info", "date_difference", "shift_date", "convert_timezone", "list_holidays"}


@pytest.fixture(autouse=True)
def fixed_config(monkeypatch):
    monkeypatch.setenv("DATETIME_TIMEZONE", "Europe/Prague")
    monkeypatch.setenv("DATETIME_COUNTRY", "CZ")
    monkeypatch.setenv("DATETIME_LOCALE", "cs")
    # Monday 7 December 2026, 06:30 Prague time.
    monkeypatch.setattr(server, "_now", lambda tz: DateTime(2026, 12, 7, 6, 30, tzinfo=tz))


async def call(name, args=None):
    async with Client(server.mcp) as c:
        return (await c.call_tool(name, args or {})).data


async def test_every_tool_annotated():
    async with Client(server.mcp) as c:
        tools = await c.list_tools()
    assert {t.name for t in tools} == TOOLS
    for t in tools:
        a = t.annotations
        assert t.title and t.title != t.name
        assert t.description
        assert None not in (a.read_only_hint, a.destructive_hint, a.idempotent_hint, a.open_world_hint)
        assert a.read_only_hint is True and a.destructive_hint is False
        assert a.open_world_hint is False
        for p in t.input_schema.get("properties", {}).values():
            assert p.get("description")


async def test_read_only_mode_keeps_all_tools(monkeypatch):
    monkeypatch.setenv("DATETIME_READ_ONLY", "true")
    async with Client(server.mcp) as c:
        assert {t.name for t in await c.list_tools()} == TOOLS


async def test_current_datetime():
    now = await call("get_current_datetime")
    assert now["iso"] == "2026-12-07T06:30:00+01:00"
    assert now["weekday"] == "pondělí" and now["weekday_number"] == 1
    assert now["iso_week"] == 50 and now["is_working_day"] is True and now["is_dst"] is False
    assert now["previous_working_day"] == "2026-12-04"
    assert now["next_working_day"] == "2026-12-08"
    utc = await call("get_current_datetime", {"timezone": "UTC"})
    assert utc["utc_offset"] == "+00:00"


@pytest.mark.parametrize("day", ["2026-04-06", "2026-10-28", "2026-12-24"])
async def test_czech_holidays(day):
    info = await call("get_date_info", {"date": day})
    assert info["is_holiday"] is True and info["is_working_day"] is False and info["holiday_name"]


async def test_working_days_skip_weekend_and_holidays():
    # Wed 23 Dec + 2 working days: 24-26 Dec holidays, 27 Sunday -> Mon 28, Tue 29.
    assert (await call("shift_date", {"date": "2026-12-23", "working_days": 2}))["date"] == "2026-12-29"
    assert (await call("shift_date", {"date": "2026-01-31", "months": 1}))["date"] == "2026-02-28"
    diff = await call("date_difference", {"start": "2026-12-07", "end": "2026-12-01"})
    assert diff["days"] == -6 and diff["working_days"] == -4


async def test_dst_transition_prague():
    summer = await call("convert_timezone", {"datetime": "2026-03-29T03:30:00", "to_timezone": "UTC"})
    assert summer["result"] == "2026-03-29T01:30:00+00:00"
    winter = await call("convert_timezone", {"datetime": "2026-03-29T01:30:00", "to_timezone": "UTC"})
    assert winter["result"] == "2026-03-29T00:30:00+00:00"
    explicit = await call("convert_timezone", {"datetime": "2026-07-01T12:00:00Z", "to_timezone": "Europe/Prague"})
    assert explicit["result"] == "2026-07-01T14:00:00+02:00" and explicit["is_dst"] is True


async def test_list_holidays():
    names = {h["date"] for h in await call("list_holidays", {"year": 2026})}
    assert {"2026-01-01", "2026-05-08", "2026-12-26"} <= names


@pytest.mark.parametrize(
    "name,args",
    [
        ("get_date_info", {"date": "2026-13-01"}),
        ("get_date_info", {"date": "2026-12-07", "country": "XX"}),
        ("get_current_datetime", {"timezone": "Mars/Olympus"}),
        ("shift_date", {"date": "2099-12-31", "months": 24}),
        ("convert_timezone", {"datetime": "yesterday", "to_timezone": "UTC"}),
    ],
)
async def test_invalid_input_is_a_clean_tool_error(name, args):
    with pytest.raises(ToolError) as error:
        await call(name, args)
    assert "Traceback" not in str(error.value)


def test_manifest_matches_server_and_readme():
    manifest = json.loads((ROOT / "server.json").read_text())
    ext = manifest["_meta"]["io.modelcontextprotocol.registry/publisher-provided"]["cz.vitexsoftware.mcp"]
    assert {t["name"] for t in ext["tools"]} == TOOLS
    assert ext["uuid"] == "0a3a5231-8853-433a-a331-a5b7ed46260e"
    assert ext["topics"]
    variables = {v["name"] for v in manifest["packages"][0]["environmentVariables"]}
    source = "".join(p.read_text() for p in (ROOT / "src" / "mcp_server_datetime").glob("*.py"))
    assert set(re.findall(r'"(DATETIME_[A-Z_]+)"', source)) <= variables
    readme = (ROOT / "README.md").read_text()
    for name in variables:
        assert f"`{name}`" in readme
