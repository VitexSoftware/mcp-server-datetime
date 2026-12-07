# mcp-server-datetime

[Clock](mcp-server-datetime.svg?raw=true)

Model Context Protocol (MCP) server that gives AI agents a reliable sense of
time. Language models do not know today's date; this server tells them the
current date and time in a configured time zone and answers calendar
questions offline and deterministically: weekdays, ISO weeks, public
holidays, working days, date arithmetic and time-zone conversion.

Typical use: an unattended agent (for example the MultiFlexi
*MCPRack LLM Agent* producing a daily morning briefing) calls
`get_current_datetime` first, then decides what is overdue or due today.

## Install

```bash
apt install mcp-server-datetime            # the server, /usr/bin/mcp-server-datetime
apt install mcprack-mcp-server-datetime    # registers it in a local mcprack
```

For development: `pip install -e .` and run `mcp-server-datetime` (stdio).

## Configuration

No secrets are needed. All variables are optional.

| Variable | Default | Meaning |
|---|---|---|
| `DATETIME_TIMEZONE` | `Europe/Prague` | Default IANA time zone |
| `DATETIME_COUNTRY` | `CZ` | Default ISO 3166-1 alpha-2 country for public holidays |
| `DATETIME_LOCALE` | `cs` | Language of weekday, month and holiday names (`cs` or `en`) |
| `DATETIME_TRANSPORT` | `stdio` | MCP transport |
| `DATETIME_READ_ONLY` | `true` | Accepted for mcprack uniformity; every tool is read-only |

Every tool accepts optional `timezone`/`country` arguments that override the
defaults for one call.

## Tools

All tools are local computations: annotations `readOnly`, not destructive,
idempotent, closed-world (`READ_ONLY_ANNOTATIONS` with `open_world_hint=False`).

| Tool | Returns |
|---|---|
| `get_current_datetime` | Now: ISO 8601, time, zone, UTC offset, DST, unix timestamp, weekday, ISO week, day of year, holiday, working day, previous/next working day |
| `get_date_info` | The same calendar facts for a given day |
| `date_difference` | Calendar days, weeks and working days between two dates (negative if end < start) |
| `shift_date` | Date moved by months, weeks, days and then working days (skipping weekends and holidays) |
| `convert_timezone` | A date-time converted to another IANA time zone |
| `list_holidays` | Public holidays of a year |

Limits: years 1900–2100, shifts up to 36 500 days / 1 200 months / 10 000
working days. Invalid input returns a short error without a traceback.

Public holidays come from the [holidays](https://github.com/vacanza/holidays)
library (Debian package `python3-holidays`).

## Tests

```bash
pytest
python3 -m mcprack.manifest sync --check server.json -- mcp-server-datetime
```

## License

MIT
