"""Values for Chromium's own date and time fields. They take single keys, one part after the other."""

import re
from dataclasses import dataclass
from datetime import date, time

FORMATS = "YYYY-MM-DD, HH:MM, YYYY-MM-DD HH:MM, YYYY-MM for a month, or YYYY-W01 for a week"
MONTHS = (
    "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
    "December",
)


@dataclass(frozen=True)
class Moment:
    """A date, a month (without a day), a week or a time, or a date with a time. 0 or empty: not given."""

    year: int = 0
    month: int = 0
    day: int = 0
    week: int = 0
    clock: tuple[int, ...] = ()  # Hour, minute and perhaps second.


def parse(text: str) -> Moment | None:
    """None if the text is no date or time. ValueError if there is no such day, or if it can mean two days."""
    year = month = day = week = 0
    clock: tuple[int, ...] = ()
    half = ""
    for part in re.split(r"[T\s,]+", text.strip()):
        if found := re.fullmatch(r"(\d{4})([-/.])(\d{1,2})\2(\d{1,2})", part):
            year, month, day = int(found[1]), int(found[3]), int(found[4])
        elif found := re.fullmatch(r"(\d{1,2})([-/.])(\d{1,2})\2(\d{4})", part):
            first, second, year = int(found[1]), int(found[3]), int(found[4])
            if max(first, second) <= 12 and first != second:
                raise ValueError(f"{part} can mean two days. Write it as YYYY-MM-DD")
            month, day = (first, second) if second > 12 else (second, first)
        elif found := re.fullmatch(r"(\d{4})-(\d{1,2})", part):
            year, month = int(found[1]), int(found[2])
        elif found := re.fullmatch(r"(\d{1,2})/(\d{4})", part):
            year, month = int(found[2]), int(found[1])
        elif found := re.fullmatch(r"(\d{4})-?W(\d{1,2})", part, re.I):
            year, week = int(found[1]), int(found[2])
        elif found := re.fullmatch(r"(\d{1,2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?([AP]M)?", part, re.I):
            clock, half = tuple(int(n) for n in found.groups()[:3] if n), (found[4] or "").upper()
        elif clock and part.upper() in ("AM", "PM"):
            half = part.upper()
        else:
            return None
    if half:
        clock = clock[0] % 12 + 12 * (half == "PM"), *clock[1:]
    try:
        if week:
            date.fromisocalendar(year, week, 1)
        elif year:
            date(year, month, day or 1)
        if clock:
            time(*clock)
    except ValueError:
        raise ValueError(f"{text.strip()} does not exist") from None
    return Moment(year, month, day, week, clock)


def keys(moment: Moment, first: str, with_time: bool) -> tuple[list[str], str]:
    """The keys to press in a field and what it shows then.

    first is what the field asks for first: "month" (mm), "day" (dd), "name" of the month, "week" or "time".
    with_time: a time follows the date. ValueError if the field needs something else than this moment.
    """
    m, clock = moment, moment.clock
    if first == "time":
        if not clock:
            raise ValueError("this field takes a time, HH:MM")
        return _half_day(clock)
    if first == "week":
        if not (m.week or m.day):
            raise ValueError("this field takes a week, YYYY-W01")
        year, week = (m.year, m.week) if m.week else date(m.year, m.month, m.day).isocalendar()[:2]
        return [*_digits(week, 53), *f"{year:04}"], f"Week {week:02}, {year}"
    if first == "name":
        if not m.month:
            raise ValueError("this field takes a month, YYYY-MM")
        name = MONTHS[m.month - 1]
        return [*name[:3].lower(), "Right", *f"{m.year:04}"], f"{name} {m.year}"
    if not m.day:
        raise ValueError(f"this field takes a date, YYYY-MM-DD{' HH:MM' if with_time else ''}")
    parts = [(m.month, 12), (m.day, 31)]
    if first == "day":
        parts.reverse()
    pressed = [*"".join(_digits(*part) for part in parts), *f"{m.year:04}"]
    shown = "/".join([*(f"{number:02}" for number, _ in parts), f"{m.year:04}"])
    if with_time and clock:
        # The year takes six digits, so the next part has to be entered with a key.
        more, text = _half_day(clock) if first == "month" else _whole_day(clock)
        pressed, shown = [*pressed, "Right", *more], f"{shown}, {text}"
    return pressed, shown


def _digits(number: int, most: int) -> str:
    """The keys for one part. The field goes on to the next part when no further digit fits."""
    return str(number) if 10 * number > most else f"{number:02}"


def _half_day(clock: tuple[int, ...]) -> tuple[list[str], str]:
    hour, half = clock[0] % 12 or 12, "PM" if clock[0] >= 12 else "AM"
    pressed = _digits(hour, 12) + "".join(_digits(n, 59) for n in clock[1:]) + half[0].lower()
    return [*pressed], ":".join(f"{n:02}" for n in (hour, *clock[1:])) + f" {half}"


def _whole_day(clock: tuple[int, ...]) -> tuple[list[str], str]:
    pressed = _digits(clock[0], 23) + "".join(_digits(n, 59) for n in clock[1:])
    return [*pressed], ":".join(f"{n:02}" for n in clock)
