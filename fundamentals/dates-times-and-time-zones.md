---
title: Dates, times and time zones
category: fundamentals
tags: [datetime, time-zones, dst, utc, iso-8601, rfc-3339, scheduling, calendar, tzdata]
use_cases:
  - "a weekly meeting moved by one hour after the clocks changed"
  - "decide how to store timestamps, birthdays and future appointments in the database"
  - "a daily job ran twice or not at all on the night of the daylight saving change"
  - "a report for one day includes rows from the previous day for users abroad"
  - "add one month to 31 January and get a predictable billing date"
status: draft
last_verified: 2026-12-25
applies_to: ["python >=3.10"]
sources:
  - https://www.rfc-editor.org/info/rfc9557
  - https://datatracker.ietf.org/doc/html/rfc9557
  - https://peps.python.org/pep-0495/
  - https://docs.python.org/library/zoneinfo.html
  - https://www.bipm.org/en/cgpm-2022/resolution-4
---

# Dates, times and time zones

## Summary
"Store everything in UTC" is right for things that have happened and wrong for things people have planned. An instant, a local date and a local time in a place are three different types, and most bugs come from converting one to another by accident. Name the type first, store a zone name such as `Europe/Paris` whenever a human chose the wall-clock time, and let a maintained time-zone database do the arithmetic.

## Key concepts
- **Instant:** a point on the global timeline, such as an order time or a log line. Store as UTC, and convert only for display.
- **Local date:** a calendar day with no time or zone, such as a birthday or an invoice date. Store as a date. Turning it into midnight UTC shifts it by a day for some readers.
- **Local date-time plus zone:** "09:00 on 14 March in New York". The instant depends on rules that governments may still change.
- **Offset and zone are different things:** `+02:00` is a number at one moment; `Europe/Berlin` is a set of rules past and future. An offset cannot tell you next month's offset.
- **Time-zone database (tzdata, IANA):** the rules, updated when countries change them. Your OS, language runtime, database and each user's phone all carry separate copies.
- **Gap and fold:** when clocks go forward, some local times do not exist; when they go back, some happen twice. Python marks the second one with `fold=1` (PEP 495).
- **Period or duration:** "one day later" (same wall clock) differs from "24 hours later" across a clock change.
- **RFC 3339:** the timestamp format for APIs, `2026-03-14T13:00:00Z`. RFC 9557 (2024) adds an optional suffix with a zone name: `2026-03-14T09:00:00-04:00[America/New_York]`.
- **Wall clock and monotonic clock:** wall time can jump; measure elapsed time with a monotonic clock ([[time-clocks-and-ordering]]).
- **Leap seconds:** occasional corrections to UTC. The 2022 metrology conference resolved to raise the permitted UT1-UTC difference in or before 2035, which would end them in their current form for a long time.

## When to use / scenarios
- **Audit logs, payments, sensor data:** a UTC instant (`timestamptz` in PostgreSQL, which stores an instant and not the zone).
- **Calendar events, opening hours, "send at 8 am local":** local time plus zone name as the source of truth, with a computed UTC instant for indexing. Recompute it when tzdata changes.
- **Birthdays, holidays, due dates:** a plain date type.
- **Daily totals:** say whose day it is. Compute the start and end instants of that local day and query the half-open range.
- **Batch schedules:** run in UTC, or outside the hours at which local clocks change ([[design-job-scheduler]]).
- **When NOT to store UTC only:** future events agreed in local time. If the country changes its rules, the stored instant is an hour out and nothing shows what was intended.

## How it works / example
```
past event  -> instant (UTC) -------------------------> show in viewer's zone
future plan -> local time + zone name -> resolve --+--> instant for queue/index
                         ^                         |
                         +--- tzdata update: recompute
```

```python
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import calendar

NY, UTC = ZoneInfo("America/New_York"), timezone.utc

def resolve(local, tz):
    """Local wall time -> (instant, 'ok' | 'gap' | 'fold')."""
    first = local.replace(tzinfo=tz, fold=0)
    second = local.replace(tzinfo=tz, fold=1)
    if first.utcoffset() == second.utcoffset():
        return first.astimezone(UTC), "ok"
    exists = first.astimezone(UTC).astimezone(tz).replace(tzinfo=None) == local
    # gap: fold=0 lands after the jump; fold: fold=0 is the first occurrence
    return first.astimezone(UTC), "fold" if exists else "gap"

# weekly 09:00 meeting: same wall time, different instants
a, _ = resolve(datetime(2026, 3, 5, 9), NY)
b, _ = resolve(datetime(2026, 3, 12, 9), NY)
assert (a.hour, b.hour) == (14, 13)                         # DST began on 8 March 2026
assert b - a == timedelta(days=7) - timedelta(hours=1)

assert resolve(datetime(2026, 3, 8, 2, 30), NY)[1] == "gap"
assert resolve(datetime(2026, 11, 1, 1, 30), NY)[1] == "fold"

def day_bounds(d, tz):
    """Half-open UTC range of one local calendar day."""
    start = datetime(d.year, d.month, d.day, tzinfo=tz)
    nxt = d + timedelta(days=1)
    end = datetime(nxt.year, nxt.month, nxt.day, tzinfo=tz)
    return start.astimezone(UTC), end.astimezone(UTC)

lo, hi = day_bounds(date(2026, 3, 8), NY)
assert hi - lo == timedelta(hours=23)                       # not every day has 24 hours

def add_months(anchor, n):
    """Always count from the anchor date, so 31 Jan bills on 28 Feb, then 31 Mar."""
    y, m = divmod(anchor.month - 1 + n, 12)
    y, m = anchor.year + y, m + 1
    return date(y, m, min(anchor.day, calendar.monthrange(y, m)[1]))

start = date(2026, 1, 31)
assert [add_months(start, n).day for n in range(1, 4)] == [28, 31, 30]

# Python trap: same-zone subtraction ignores the clock change
x, y = datetime(2026, 3, 8, 0, tzinfo=NY), datetime(2026, 3, 9, 0, tzinfo=NY)
assert y - x == timedelta(hours=24)                         # wall-clock difference
assert y.astimezone(UTC) - x.astimezone(UTC) == timedelta(hours=23)
```

Suggested columns for a calendar event:

| Column | Example | Purpose |
|---|---|---|
| `local_start` | `2027-03-29 09:00` (no zone) | what the user chose |
| `tz_name` | `Europe/Paris` | rules to apply |
| `starts_at_utc` | derived | index, reminders, conflict checks |
| `tzdata_version` | `2026b` | which rows to recompute after an update |

## Trade-offs
- **UTC only:** simple, sortable, unambiguous; loses intent for future local events.
- **Local plus zone:** keeps the intent; needs a derived instant and a recompute job.
- **Gap and fold policy:** shift forward, skip, or run on the first occurrence. Any of them can be right if it is written down; idempotent jobs make the choice less risky ([[idempotency-and-exactly-once]]).
- **Injected clock or direct `now()`:** passing a clock in adds a parameter and makes month ends, leap days and clock changes testable.

## Gotchas
- `datetime.utcnow()` returns a naive value that later code treats as local; it is deprecated since Python 3.12. Use `datetime.now(timezone.utc)`.
- Zone abbreviations are ambiguous: CST and IST each name several zones.
- `BETWEEN '2026-03-01' AND '2026-03-31'` on a timestamp drops nearly all of the last day. Use `>= start AND < next_start`.
- JavaScript parses `"2026-03-08"` as UTC but `"2026-03-08T00:00"` as local time.
- A cron entry at 02:30 local time may be skipped or repeated once a year.
- Slim container images may ship without tzdata. For Python install the `tzdata` package.
- Not every offset is a whole hour, and not every country changes clocks on the same date.
- Week numbers: with ISO weeks, 1 January can belong to the previous year. Pair `%V` with `%G`, not `%Y`.

## Related
- [[time-clocks-and-ordering]] - clock skew, monotonic clocks, ordering events between machines
- [[data-modeling-and-schema-design]] - choosing column types
- [[internationalization-and-localization]] - showing dates in the reader's format
- [[design-job-scheduler]] - running recurring work reliably
- [[floating-point-and-money]] - the other data type everyone gets wrong once

## References
- RFC 9557, Internet Extended Date/Time Format: https://datatracker.ietf.org/doc/html/rfc9557
- PEP 495, Local Time Disambiguation: https://peps.python.org/pep-0495/
- Python `zoneinfo`: https://docs.python.org/library/zoneinfo.html
- CGPM 2022, Resolution 4 on UTC: https://www.bipm.org/en/cgpm-2022/resolution-4
