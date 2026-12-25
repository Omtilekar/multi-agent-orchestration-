"""Finds days with a time of day in an email, and works out when that is. Small models get this wrong.

It knows English wordings only. It finds any such time, also deadlines and opening hours: the meetings agent says
which ones are meetings.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from harness.schemas import ProposedTime

MAX_TIMES = 5
DEFAULT_LENGTH = timedelta(hours=1)
MAX_TEXT_CHARS = 20_000
_MAX_GAP = 80
"""Characters between a day and its time."""
_CLOSE_GAP = 40

_WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]

_WEEKDAY = (
    r"(?:(?i:monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
    # Only with a capital: "sat" and "sun" are also words.
    r"|(?:Mon|Tues?|Wed|Thu(?:rs?)?|Fri|Sat|Sun|MON|TUE|WED|THU|FRI|SAT|SUN)\b\.?)"
)
_MONTH = (
    r"(?:january|february|march|april|may|june|july|august|september|october|november|december"
    r"|(?:jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)\b\.?)"
)
_NTH = r"\d{1,2}(?:st|nd|rd|th)?"
_DAY = re.compile(
    "|".join(
        [
            r"(?P<iso>\b20\d\d-\d\d?-\d\d?)(?=\b|T)",
            rf"(?i:(?P<month_first>\b{_MONTH} (?:the )?{_NTH}\b(?!:)(?:,? 20\d\d\b)?))",
            rf"(?i:(?P<day_first>\b{_NTH} (?:of )?{_MONTH}(?![a-z])(?:,? 20\d\d\b)?))",
            r"(?P<dotted>(?<![\d.])\d{1,2}\.\d{1,2}\.20\d\d\b)",
            r"(?P<slashed>(?<![\d/])\d{1,2}/\d{1,2}(?:/(?:20)?\d\d)?(?![\d/]))",
            rf"(?P<weekday>\b(?i:(?:next|this|coming) )?{_WEEKDAY}(?![a-z]))",
            r"(?i:(?P<nth>\bthe \d{1,2}(?:st|nd|rd|th)\b))",
            r"(?i:(?P<relative>\b(?:the day after tomorrow|today|tonight|tomorrow|tmrw)\b))",
        ]
    )
)

_HALF = r"(?:\s?(?:[ap]\.m\.|[ap]m\b))"
_CLOCK = rf"(?:(?:[01]?\d|2[0-3])[:.][0-5]\d{_HALF}?|(?:1[0-2]|0?[1-9]){_HALF}|noon\b|midday\b)"
_BARE = r"(?:1[0-2]|[1-9])"
_ZONES = {
    "utc": "UTC", "gmt": "UTC",
    "et": "America/New_York", "est": "America/New_York", "edt": "America/New_York",
    "ct": "America/Chicago", "cst": "America/Chicago", "cdt": "America/Chicago",
    "mt": "America/Denver", "mst": "America/Denver", "mdt": "America/Denver",
    "pt": "America/Los_Angeles", "pst": "America/Los_Angeles", "pdt": "America/Los_Angeles",
    "cet": "Europe/Berlin", "cest": "Europe/Berlin", "bst": "Europe/London", "ist": "Asia/Kolkata",
}  # fmt: skip
"""People write EST in summer too and mean the time in New York, so each name stands for a place."""
_OFFSET = r"[+-](?:1[0-4]|0?\d)(?::?[0-5]\d)?(?![\d:])"
_ZONE_WORDS = {"eastern": "et", "central": "ct", "mountain": "mt", "pacific": "pt"}
# "3pm Eastern" is a zone, "3pm Mountain View" is not.
_ZONE = (
    rf"(?:\s*\(?(?:(?P<zone>(?:utc|gmt){_OFFSET}|(?:{'|'.join(_ZONES)})\b)"
    rf"|(?P<zone_word>{'|'.join(_ZONE_WORDS)})\b(?:\s+(?:standard |daylight )?time\b|(?!\s+(?!{_WEEKDAY})(?-i:[A-Z]))))\)?)"
)
_TO = r"\s?(?:-|\u2013|\u2014|\bto\b|\buntil\b|\btill?\b)\s?"
_TIME = re.compile(
    "|".join(
        [
            rf"(?<=\dT)(?P<iso>(?:[01]\d|2[0-3]):[0-5]\d)(?::\d\d(?:\.\d+)?)?(?P<offset>Z\b|{_OFFSET})?",
            rf"(?<![\d.:/$\u20ac\u00a3-])(?P<start>{_CLOCK}|{_BARE}(?={_TO}{_CLOCK}))(?:{_TO}(?P<end>{_CLOCK}|{_BARE}\b(?![.:/%\d])))?{_ZONE}?",
            rf"(?<=\bbetween )(?P<from>{_CLOCK}|{_BARE}) and (?P<until>{_CLOCK})",
            # A number alone is a time only after "at", and not in "at 5 places".
            rf"(?<=\bat )(?P<bare>{_BARE})(?: o['\u2019]?clock)?(?=\s*(?:[,.;!?)]|$|\n|\b(?:on|or|and|works?|if|for|in|to|this|next|today|tomorrow)\b|{_WEEKDAY}))",
        ]
    ),
    re.IGNORECASE,
)
_ON = re.compile(r"[\s(]*(?:\bon\b)[\s(]*(?:the\s)?", re.IGNORECASE)
_BEFORE_TIME = re.compile(r"[\s(@]*(?:(?:at|from|around|about|between|by)\b\s*)?", re.IGNORECASE)
_JOINS_DAYS = re.compile(r"[\s,(]*(?:the\s)?", re.IGNORECASE)

# What comes after these is an older email.
_OLDER = re.compile(
    r"^[ \t]*(?:On\b[^\n]{0,200}(?:\n[^\n]{0,200})?\bwrote:"
    r"|-{2,}\s?Original Message\s?-{2,}|_{10,}\s*$|From:[^\n]*\n(?:Sent|Date):)",
    re.MULTILINE,
)


@dataclass(frozen=True)
class _Day:
    start: int
    end: int
    day: date
    exact: bool
    """A date, not only the name of a day."""
    doubt: str | None = None


@dataclass(frozen=True)
class _Clock:
    start: int
    end: int
    begins: time
    ends: time | None
    zone: str | None
    doubt: str | None = None


def find_times(subject: str, body: str, received_at: datetime, now: datetime) -> list[ProposedTime]:
    """Times that are still to come, in the order of the email. A time without a zone is meant as the time on
    this PC."""
    text = own_text(f"{subject}\n{body}")
    days = _merged(text, list(_days(text, received_at.astimezone().date())))
    found: dict[datetime, ProposedTime] = {}
    for clock in _clocks(text):
        day = _day_of(clock, days, text)
        if day is None:
            continue
        try:
            proposed = _proposed(text, day, clock)
        except (OverflowError, ValueError, OSError):  # a year that no clock knows
            continue
        if proposed.starts_at > now:
            found.setdefault(proposed.starts_at, proposed)
    return list(found.values())[:MAX_TIMES]


def own_text(text: str) -> str:
    """Without the older emails that the sender quotes, and on lines without odd spaces."""
    text = text[:MAX_TEXT_CHARS].replace("\r\n", "\n")
    text = re.sub(r"[^\S\n]", " ", text)
    if older := _OLDER.search(text):
        text = text[: older.start()]
    return "\n".join(line for line in text.split("\n") if not line.lstrip().startswith(">"))


def _days(text: str, received: date) -> Iterator[_Day]:
    for match in _DAY.finditer(text):
        kind, words = str(match.lastgroup), match[0].lower()
        numbers = [int(number) for number in re.findall(r"\d+", words)]
        doubt, exact = None, True
        found: date | None
        if kind == "iso":
            found = _date(*numbers)
        elif kind in ("month_first", "day_first"):
            letters = next(w[:3] for w in re.findall(r"[a-z]+", words) if w[:3] in _MONTHS)
            month = _MONTHS.index(letters) + 1
            found = _nearest(received, month, *numbers)
        elif kind == "dotted":
            found = _date(numbers[2], numbers[1], numbers[0])
        elif kind == "slashed":
            if words == "24/7":
                continue
            month, day = numbers[:2]
            if month > 12:
                month, day = day, month
            elif day <= 12 and day != month:
                doubt = f"{match[0]} was read as month and day."
            found = _nearest(received, month, day, *numbers[2:])
        elif kind == "nth":
            found = _next_with(received, numbers[0])
        elif kind == "relative":
            after = {"the day after tomorrow": 2, "tomorrow": 1, "tmrw": 1}.get(words, 0)
            found = received + timedelta(days=after)
        else:
            exact = False
            found, doubt = _weekday(words, received)
        if found:
            yield _Day(match.start(), match.end(), found, exact, doubt)


def _weekday(words: str, received: date) -> tuple[date, str | None]:
    name = re.sub(r"^(?:next|this|coming) ", "", words)[:3]
    day = received + timedelta(days=(_WEEKDAYS.index(name) - received.weekday()) % 7)
    if not words.startswith("next "):
        return day, None
    if day == received:
        return day + timedelta(days=7), None
    if day.isocalendar()[:2] != received.isocalendar()[:2]:  # it is in the next week already
        return day, None
    later = day + timedelta(days=7)
    return later, f'"{words.title()}" can also mean {day:%A, %B} {day.day}.'.replace("Next", "next")


def _nearest(received: date, month: int, day: int, year: int | None = None) -> date | None:
    """Without a year: the one that is closest to the day the email came."""
    if year is not None:
        return _date(year if year > 99 else 2000 + year, month, day)
    years = (received.year + shift for shift in (-1, 0, 1))
    possible = [found for year in years if (found := _date(year, month, day))]
    return min(possible, key=lambda found: abs(found - received), default=None)


def _next_with(received: date, day: int) -> date | None:
    for months in range(3):
        month = received.month + months
        found = _date(received.year + (month - 1) // 12, (month - 1) % 12 + 1, day)
        if found and found >= received:
            return found
    return None


def _date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _merged(text: str, days: Sequence[_Day]) -> list[_Day]:
    """ "Thursday, January 7" is one day, and the date counts."""
    merged: list[_Day] = []
    for day in days:
        last = merged[-1] if merged else None
        if last is None or not _JOINS_DAYS.fullmatch(text[last.end : day.start]) or (
            last.exact == day.exact
        ):  # fmt: skip
            merged.append(day)
            continue
        named, exact = (day, last) if last.exact else (last, day)
        doubt = exact.doubt
        if named.day.weekday() != exact.day.weekday():
            doubt = f"The mail names a {named.day:%A}, but {exact.day:%B} {exact.day.day} is a {exact.day:%A}."
        elif doubt:  # the day of the week settles how the numbers are meant
            doubt = None
        merged[-1] = _Day(last.start, day.end, exact.day, True, doubt)
    return merged


def _clocks(text: str) -> Iterator[_Clock]:
    for match in _TIME.finditer(text):
        first = match["iso"] or match["start"] or match["from"] or match["bare"]
        last = match["end"] or match["until"]
        begins, guessed = _time(first, last)
        ends = _time(last, first)[0] if last else None
        if begins is None:
            continue
        if ends and ends <= begins and begins.hour - ends.hour < 12:  # else it ends after midnight
            ends = None
        doubt = "The mail does not say if it is morning or afternoon." if guessed else None
        zone = (match["zone"] or match["zone_word"] or match["offset"] or "").lower() or None
        yield _Clock(match.start(), match.end(), begins, ends, zone, doubt)


def _time(words: str, other: str | None) -> tuple[time | None, bool]:
    """The time of day, and whether morning or afternoon is a guess. `other` is the other end of a range."""
    words = words.lower()
    if words in ("noon", "midday"):
        return time(12), False
    hour, *rest = [int(number) for number in re.findall(r"\d+", words)]
    minute = rest[0] if rest else 0
    if half := _half(words):
        if not 1 <= hour <= 12:
            return (time(hour, minute), False) if hour < 24 else (None, False)
        return time(hour % 12 + (12 if half == "p" else 0), minute), False
    if hour > 12 or hour == 0 or words.startswith("0"):
        return time(hour, minute), False
    if other and (half := _half(other.lower())):
        other_hour = int(re.findall(r"\d+", other)[0]) % 12
        same = hour % 12 + (12 if half == "p" else 0)
        # In "11-1 pm" the first one is in the morning.
        return time(same - 12 if hour % 12 > other_hour and same >= 12 else same, minute), False
    if other and re.match(r"(?:1[3-9]|2\d|0)", other):
        return time(hour, minute), False
    return time(hour + 12 if hour < 8 else hour, minute), hour != 12


def _half(words: str) -> str | None:
    found = re.search(r"([ap])\.?m", words)
    return found[1] if found else None


def _day_of(clock: _Clock, days: Sequence[_Day], text: str) -> _Day | None:
    """The day that belongs to a time: "3 pm on Friday" before "Friday 3 pm" before any day close by."""
    before = max((d for d in days if d.end <= clock.start), key=lambda d: d.end, default=None)
    after = min((d for d in days if d.start >= clock.end), key=lambda d: d.start, default=None)
    gap_before = text[before.end : clock.start] if before else ""
    gap_after = text[clock.end : after.start] if after else ""
    if after and _ON.fullmatch(gap_after):
        return after
    if before and _BEFORE_TIME.fullmatch(gap_before):
        return before
    if after and not gap_after.strip():
        return after
    if before and len(gap_before) <= _MAX_GAP:
        return before
    return after if after and len(gap_after) <= _CLOSE_GAP else None


def _proposed(text: str, day: _Day, clock: _Clock) -> ProposedTime:
    zone = _zone(clock.zone)
    doubts = [day.doubt, clock.doubt]
    starts = _moment(day.day, clock.begins, zone)
    if clock.ends:
        next_day = clock.ends <= clock.begins
        ends = _moment(day.day + timedelta(days=next_day), clock.ends, zone)
    else:
        ends = (starts.astimezone(UTC) + DEFAULT_LENGTH).astimezone()
    if clock.zone and zone is None:
        doubts.append(f"The mail names the time zone {clock.zone.upper()}, which was not used.")
    elif zone and starts.utcoffset() != starts.astimezone(zone).utcoffset():
        doubts.append("The mail names another time zone. The time shown here is yours.")
    first, last = min(day.start, clock.start), max(day.end, clock.end)
    return ProposedTime(
        quote=" ".join(text[first:last].split()),
        starts_at=starts,
        ends_at=ends,
        doubt=" ".join(doubt for doubt in doubts if doubt) or None,
    )


def _moment(day: date, at: time, zone: tzinfo | None) -> datetime:
    # `astimezone` of a time without a zone takes it as local, with the summer time of that day.
    return datetime.combine(day, at, zone).astimezone()


def _zone(name: str | None) -> tzinfo | None:
    if name is None:
        return None
    if offset := re.fullmatch(r"(?:utc|gmt)?([+-])(\d\d?):?(\d\d)?", name):
        ahead = timedelta(hours=int(offset[2]), minutes=int(offset[3] or 0))
        return timezone(ahead if offset[1] == "+" else -ahead)
    if name == "z":
        return UTC
    place = _ZONES[_ZONE_WORDS.get(name, name)]
    try:
        return UTC if place == "UTC" else ZoneInfo(place)
    except ZoneInfoNotFoundError:  # Windows has no list of its own
        return None
