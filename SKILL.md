---
name: mcp-server-datetime
description: Find out the current date/time and do calendar arithmetic (working days, public holidays, time zones). Use before any reasoning about "today", "now", overdue items, deadlines or due dates.
---

# Orientation in time

You do not know today's date. Before deciding what is overdue, due today or
tomorrow, or naming anything after the date:

1. Call `get_current_datetime` (no arguments) and use its `date`, `weekday`
   and `is_working_day` fields. Never guess the date.
2. Overdue by how much: `date_difference` with `start` = due date and
   `end` = today (positive `days` = overdue).
3. Deadlines in working days: `shift_date` with `working_days`; it skips
   weekends and public holidays of the configured country.
4. A specific day: `get_date_info` (holiday name, previous/next working day).
5. Times in another zone: `convert_timezone`.

All tools are read-only and offline; calling them has no side effects.
