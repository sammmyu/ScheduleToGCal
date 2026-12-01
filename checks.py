"""Plain-code checks on the model's events, and the preview table. No AI in here.

A block stops the run. A warning is shown in the preview, and the user still decides y/n.
"""
from __future__ import annotations

import bisect
import datetime as dt
import re
import shutil
import unicodedata
from dataclasses import dataclass, field

from extract import MONTH_ABBR, WEEKDAY_ABBR, Event, Extraction

BLOCK, WARN = 'block', 'warn'

_MONTH_WORDS = {
    1: 'jan|january', 2: 'feb|february', 3: 'mar|march', 4: 'apr|april', 5: 'may', 6: 'jun|june',
    7: 'jul|july', 8: 'aug|august', 9: 'sep|sept|september', 10: 'oct|october', 11: 'nov|november',
    12: 'dec|december',
}
_WEEKDAY_WORDS = {
    0: 'mon|monday|mondays', 1: 'tue|tues|tuesday|tuesdays', 2: 'wed|weds|wednesday|wednesdays',
    3: 'thu|thur|thurs|thursday|thursdays', 4: 'fri|friday|fridays', 5: 'sat|saturday|saturdays',
    6: 'sun|sunday|sundays',
}
_MONTH_RES = {m: re.compile(rf'\b(?:{w})\b\.?', re.I) for m, w in _MONTH_WORDS.items()}
# "may" is also an ordinary word, so it only counts as a month next to a number.
_MONTH_RES[5] = re.compile(r'\d(?:st|nd|rd|th)?\s*may\b|\bmay\s*\d', re.I)
_WEEKDAY_RES = {d: re.compile(rf'\b(?:{w})\b', re.I) for d, w in _WEEKDAY_WORDS.items()}

_AMPM = r'(?:a\.?m\.?|p\.?m\.?)(?![a-z])'
_TIME = rf'(\d{{1,2}})(?:[:.](\d{{2}}))?\s*({_AMPM})?'
# A range of times like "7-10", "7:30 - 10:30", "3pm- 5pm", "7 to 9.30pm".
_TIME_RANGE_RE = re.compile(rf'(?<![\d/.:]){_TIME}\s*(?:-|to|until|till)\s*{_TIME}(?![\d/])', re.I)
# A single time that is clearly a time: it has minutes or am/pm.
_TIME_RE = re.compile(rf'(?<![\d/.:])(\d{{1,2}})(?:[:.](\d{{2}})\s*({_AMPM})?|\s*({_AMPM}))(?![\d/])', re.I)
_NOON_RE = re.compile(r'\b(?:noon|midday)\b', re.I)
_HAS_AMPM_RE = re.compile(rf'\d\s*{_AMPM}|\b(?:noon|midday|midnight)\b', re.I)
_YEAR_RE = re.compile(r'(?<!\d)(19\d\d|20\d\d)(?!\d)')
_NUMDATE_RE = re.compile(rf'(?<![\d:.])(\d{{1,2}})\s*[/.]\s*(\d{{1,2}})(?:\s*[/.]\s*(\d{{4}}|\d{{2}}))?(?![\d:])(?!\s*{_AMPM})', re.I)
_ORDINAL_RE = re.compile(r'\d(?:st|nd|rd|th)\b', re.I)

_DASHES = {ord(c): '-' for c in '‐‑‒–—―−'}
_QUOTES = {ord('‘'): "'", ord('’'): "'", ord('“'): '"', ord('”'): '"'}


def clean(s: str) -> str:
    """Same text, with the dash and quote variants that models tend to swap made plain."""
    return unicodedata.normalize('NFKC', s).translate(_DASHES).translate(_QUOTES)


def squash(s: str) -> str:
    """For matching text while ignoring case and spacing."""
    return re.sub(r'\s+', '', clean(s).lower())


@dataclass
class Problem:
    level: str            # BLOCK or WARN
    message: str
    event: int | None     # index into the events, or None for the whole run
    kind: str = ''        # warnings of the same kind are grouped in the preview
    end_fix: bool = False  # apply_rules set this event's end time


@dataclass
class Report:
    problems: list[Problem] = field(default_factory=list)

    @property
    def blocks(self) -> list[Problem]:
        return [p for p in self.problems if p.level == BLOCK]

    @property
    def warnings(self) -> list[Problem]:
        return [p for p in self.problems if p.level == WARN]

    def flagged(self, i: int) -> bool:
        # The am/pm warning applies to most rows of a typical schedule, so it doesn't earn a "!".
        return any(p.event == i and p.kind != 'ampm' for p in self.problems)


class _PastedText:
    """The pasted text, squashed, with a map back to its lines."""

    def __init__(self, text: str):
        self.lines = text.splitlines()
        squashed = [squash(line) for line in self.lines]
        self.offsets = []
        pos = 0
        for s in squashed:
            self.offsets.append(pos)
            pos += len(s)
        self.joined = ''.join(squashed)

    def _line_at(self, pos: int) -> int:
        return bisect.bisect_right(self.offsets, pos) - 1

    def _find_all(self, needle: str) -> list[tuple[int, int]]:
        spans, i = [], self.joined.find(needle)
        while needle and i != -1:
            spans.append((self._line_at(i), self._line_at(i + len(needle) - 1)))
            i = self.joined.find(needle, i + 1)
        return spans

    def locate(self, source: str) -> list[tuple[int, int]] | None:
        """Line ranges where the source text appears, or None if any part of it is missing."""
        pieces = [squash(p) for p in source.split('\n')]
        pieces = [p for p in pieces if p]
        if not pieces:
            return None
        whole = self._find_all(''.join(pieces))
        if whole:
            return whole
        spans = []
        for p in pieces:
            found = self._find_all(p)
            if not found:
                return None
            spans.extend(found)
        return spans

    def context(self, spans: list[tuple[int, int]]) -> str:
        """The full lines an event came from, plus the heading of their block (the first line of the
        paragraph, if it has no digits), e.g. "Concerts (Ashworth Town Hall):"."""
        parts = []
        for a, b in spans:
            top = a
            while top > 0 and self.lines[top - 1].strip():
                top -= 1
            if top < a and not re.search(r'\d', self.lines[top]):
                parts.append(self.lines[top])
            parts.extend(self.lines[a:b + 1])
        return '\n'.join(parts)

    def heading_months(self, line: int) -> set[int]:
        """Months named on this line or, failing that, the nearest line above that names one."""
        for i in range(line, -1, -1):
            months = months_in(self.lines[i])
            if months:
                return months
        return set()


def months_in(s: str) -> set[int]:
    return {m for m, r in _MONTH_RES.items() if r.search(s)}


def weekdays_in(s: str) -> set[int]:
    return {d for d, r in _WEEKDAY_RES.items() if r.search(s)}


def _hour_options(hour: int, ampm: str | None) -> set[int]:
    if hour > 23:
        return set()
    if ampm:
        if hour > 12:
            return set()
        base = hour % 12
        return {base + 12} if ampm.lower().startswith('p') else {base}
    return {hour, hour + 12} if hour < 12 else {hour}


def _options(h: str, mins: str | None, ampm: str | None) -> set[str]:
    m = int(mins) if mins else 0
    return {f'{hh:02d}:{m:02d}' for hh in _hour_options(int(h), ampm)} if m < 60 else set()


def times_in(s: str) -> set[str]:
    """Every HH:MM the text could mean, reading each time with and without pm."""
    found = set()
    for m in _TIME_RANGE_RE.finditer(s):
        h1, m1, ap1, h2, m2, ap2 = m.groups()
        found |= _options(h1, m1, ap1) | _options(h1, m1, ap2)   # "7-9:30pm": the pm also applies to the 7
        found |= _options(h2, m2, ap2)
    for m in _TIME_RE.finditer(s):
        h, mins, ap1, ap2 = m.groups()
        found |= _options(h, mins, ap1 or ap2)
    if _NOON_RE.search(s):
        found.add('12:00')
    return found


def range_end_for(s: str, start: str) -> str | None:
    """The end of the time range in the text that starts at this start time, if there is one:
    for "2-5pm & 6pm - 9pm" and 14:00, that is 17:00."""
    for m in _TIME_RANGE_RE.finditer(s):
        h1, m1, ap1, h2, m2, ap2 = m.groups()
        if start in _options(h1, m1, ap1) | _options(h1, m1, ap2):
            ends = sorted(e for e in _options(h2, m2, ap2) if e > start)
            if ends:
                return ends[0]
    return None


def _calls(s: str) -> list[tuple[bool, set[str]]]:
    """One entry per call the text gives a time for: whether it is a time on its own rather than a
    range, and every HH:MM its start could mean."""
    ranges = list(_TIME_RANGE_RE.finditer(s))
    calls = [(False, _options(h1, m1, ap1) | _options(h1, m1, ap2))
             for h1, m1, ap1, _, _, ap2 in (m.groups() for m in ranges)]
    rest = s
    for m in reversed(ranges):
        rest = rest[:m.start()] + ' ' + rest[m.end():]
    calls += [(True, _options(h, mins, ap1 or ap2)) for h, mins, ap1, ap2 in _TIME_RE.findall(rest)]
    calls += [(True, {'12:00'}) for _ in _NOON_RE.findall(rest)]
    return calls


def time_slots(s: str) -> int:
    """How many separate calls the text gives times for: each range ("2-5pm") counts once, and so
    does each time on its own ("Sound check 11.30am", "Concert Starts: 2pm")."""
    return len(_calls(s))


def _written_start(src: str, taken: set[str]) -> str | None:
    """The start for an event whose start time is not in its line, when the line makes it clear:
    the line's only call that no other event starts at, if that call is a time on its own."""
    free = [(alone, starts) for alone, starts in _calls(src) if not starts & taken]
    if len(free) != 1 or not free[0][0]:
        return None
    starts = free[0][1]
    if not _HAS_AMPM_RE.search(src) and not _is_24_hour(src):
        starts = {t for t in starts if not 1 <= int(t[:2]) <= 6}   # no am/pm: afternoon, as below
    return next(iter(starts)) if len(starts) == 1 else None


def _is_24_hour(s: str) -> bool:
    return any(int(m.group(1)) >= 13 for m in _TIME_RE.finditer(s))


def _day_present(day: int, s: str) -> bool:
    pattern = rf'(?<![\d:./])0?{day}(?:st|nd|rd|th)?(?!\d)(?!\s*[:.]\d)(?!\s*{_AMPM})'
    return re.search(pattern, s, re.I) is not None


def _looks_like_schedule_line(line: str) -> bool:
    if not re.search(r'\d', line):
        return False
    return bool(months_in(line) or weekdays_in(line) or _NUMDATE_RE.search(line)
                or _TIME_RE.search(line) or _ORDINAL_RE.search(line))


def _parse_time(s: str) -> dt.time | None:
    if not re.fullmatch(r'\d{2}:\d{2}', s):
        return None
    try:
        return dt.time(int(s[:2]), int(s[3:]))
    except ValueError:
        return None


def _add_months(d: dt.date, k: int) -> dt.date:
    m0 = d.month - 1 + k
    y, m = d.year + m0 // 12, m0 % 12 + 1
    for day in (d.day, 30, 29, 28):
        try:
            return dt.date(y, m, day)
        except ValueError:
            continue
    raise ValueError(d)


# Words that give each type. No word means Rehearsal. Checked in this order.
_TYPE_WORDS = {
    'Sitzprobe': re.compile(r'\bsitz', re.I),
    'Dress Rehearsal': re.compile(r'\bdress\b', re.I),
    'Sound Check': re.compile(r'\bsound\s*-?\s*check', re.I),
    'Concert': re.compile(r'\bconcert', re.I),
    'Performance': re.compile(r'\bperf|\bshows?\b|\bopening\b|\bclosing\s+night|\bmatinee|\bpreview', re.I),
}


def _hhmm(minutes: int) -> str:
    minutes = min(minutes, 23 * 60 + 59)
    return f'{minutes // 60:02d}:{minutes % 60:02d}'


def _minutes(t: dt.time) -> int:
    return t.hour * 60 + t.minute


def years_in(s: str) -> set[int]:
    """Years written in the text: 2027, or the year of a numeric date like 04/02/27."""
    years = {int(y) for y in _YEAR_RE.findall(s)}
    years |= {int(y) + (2000 if len(y) == 2 else 0) for _, m, y in _NUMDATE_RE.findall(s) if y and 1 <= int(m) <= 12}
    return years


def next_occurrence(today: dt.date, month: int, day: int) -> dt.date | None:
    """The first date with this day and month on or after today."""
    for year in (today.year, today.year + 1, today.year + 4):   # +4 covers 29 February
        try:
            d = dt.date(year, month, day)
        except ValueError:
            continue
        if d >= today:
            return d
    return None


def apply_rules(text: str, extraction: Extraction, today: dt.date) -> tuple[Extraction, list[Problem]]:
    """Applies some of the plan's rules in code, because the model doesn't always follow them:
    - a date with no year is the next one on or after today, unless the model took its year from
      somewhere in the text, like a subject line;
    - a time without am/pm is in the afternoon or evening, never 1am-6am;
    - the type comes from the wording, and no type word means Rehearsal;
    - an event with no end time lasts 3 hours, or until the next call that day if that is sooner.
    Returns the corrected events and a warning for each change, so the preview shows it."""
    pasted = _PastedText(text)
    text_years = years_in(clean(text))
    events, changes = [], []
    assumed_end: set[int] = set()
    for i, ev in enumerate(extraction.events):
        update = {}
        src = clean(ev.source)

        try:
            date = dt.date.fromisoformat(ev.date)
        except ValueError:
            date = None     # not a real date: the checks block it
        if date is not None and not years_in(src) and date.year not in text_years:
            nxt = next_occurrence(today, date.month, date.day)
            if nxt is not None and nxt != date:
                update['date'] = nxt.isoformat()
                changes.append(Problem(WARN, "The text gives no year, so the model's year was changed to the next "
                                             'time that date comes around from today.', i, 'year'))

        if not _HAS_AMPM_RE.search(src) and not _is_24_hour(src):
            for name in ('start', 'end'):
                t = _parse_time(getattr(ev, name))
                if t is not None and 1 <= t.hour <= 6:
                    new = f'{t.hour + 12:02d}:{t.minute:02d}'
                    update[name] = new
                    changes.append(Problem(WARN, f'The {name} time was changed from {getattr(ev, name)} to {new}: '
                                                 'the line has no am/pm, so it is read as afternoon or evening.', i))

        # A start the line doesn't give: the model sometimes reads a time on its own as an end and
        # makes up a start ("12th December 4pm, Concert 6pm" gave a sound check 12:00-16:00). If
        # the line has one time that no other event from the line or that day starts at, start
        # there. If any of those other events also has a made-up start, which goes where is unclear.
        start_text = update.get('start', ev.start)
        if start_text not in times_in(src) and _parse_time(start_text) is not None:
            others = [o for j, o in enumerate(extraction.events)
                      if j != i and (o.date == ev.date or squash(o.source) == squash(ev.source))]
            if all(o.start in times_in(clean(o.source)) for o in others):
                new = _written_start(src, {o.start for o in others})
                if new:
                    update['start'] = new
                    changes.append(Problem(WARN, f'The start time was changed from {start_text} to {new}, the '
                                                 "line's time that no other event starts at.", i))

        if ev.type != 'Rehearsal':
            spans = pasted.locate(ev.source)
            words = pasted.context(spans) if spans else ev.source
            if not _TYPE_WORDS[ev.type].search(words):
                new = next((t for t, r in _TYPE_WORDS.items() if r.search(words)), 'Rehearsal')
                update['type'] = new
                changes.append(Problem(WARN, f'The type was changed from {ev.type} to {new}: nothing in the line '
                                             f'says {ev.type}.', i))

        # An end the line doesn't give, when the line has a range starting at this start time:
        # take the range's end ("2-5pm" ends at 17:00, whatever the model said).
        options = times_in(src)
        end_text = update.get('end', ev.end)
        if end_text not in options and _parse_time(end_text) is not None:
            from_range = range_end_for(src, update.get('start', ev.start))
            if from_range and from_range != end_text:
                update['end'] = from_range
                changes.append(Problem(WARN, f'The end time was changed from {end_text} to {from_range}, '
                                             'to match the time range in the line.', i, end_fix=True))

        # No end time in the line: 3 hours, whatever the model guessed.
        start_text = update.get('start', ev.start)
        start = _parse_time(start_text)
        end_text = update.get('end', ev.end)
        no_end = end_text not in options or end_text == start_text
        if start is not None and _parse_time(end_text) is not None and no_end:
            assumed_end.add(i)
            three_hours = _hhmm(_minutes(start) + 180)
            if end_text != three_hours:
                update['end'] = three_hours
                changes.append(Problem(WARN, f'The line gives no end time, so it was set to 3 hours after the '
                                             f'start ({three_hours}).', i, end_fix=True))

        events.append(ev.model_copy(update=update) if update else ev)

    # An assumed end can't run past the next call that day: a sound check ends when the concert starts.
    for i in sorted(assumed_end):
        ev = events[i]
        start, end = _parse_time(ev.start), _parse_time(ev.end)
        if start is None or end is None or end <= start:
            continue
        later = [_parse_time(o.start) for j, o in enumerate(events) if j != i and o.date == ev.date]
        later = [t for t in later if t is not None and start < t < end]
        if later:
            new = min(later).strftime('%H:%M')
            events[i] = ev.model_copy(update={'end': new})
            changes.append(Problem(WARN, f'Its end time is not in the line, so it now ends at {new}, when the '
                                         'next call that day starts.', i, end_fix=True))
    return Extraction(events=events, unclear=extraction.unclear), changes


def review(text: str, extraction: Extraction, today: dt.date) -> tuple[Extraction, Report]:
    """apply_rules, sort into date order, then check. This is what main.py and the test runner use."""
    fixed, changes = apply_rules(text, extraction, today)
    order = sorted(range(len(fixed.events)), key=lambda i: (fixed.events[i].date, fixed.events[i].start))
    row = {old: new for new, old in enumerate(order)}
    fixed = Extraction(events=[fixed.events[i] for i in order], unclear=fixed.unclear)
    for p in changes:
        if p.event is not None:
            p.event = row[p.event]
    report = check(text, fixed, today)
    # A row whose end time the rules set already says so; drop the check's "assumed" warning for it.
    fixed_end = {p.event for p in changes if p.end_fix}
    report.problems = changes + [p for p in report.problems
                                 if not (p.kind == 'end-assumed' and p.event in fixed_end)]
    return fixed, report


def missed_lines(text: str, extraction: Extraction) -> list[str]:
    """Lines that look like a date or time but made no event and aren't listed as unclear."""
    pasted = _PastedText(text)
    covered: set[int] = set()
    for source in [e.source for e in extraction.events] + list(extraction.unclear):
        for a, b in pasted.locate(source) or []:
            covered.update(range(a, b + 1))
    return [line.strip() for n, line in enumerate(pasted.lines)
            if n not in covered and _looks_like_schedule_line(line)]


def check(text: str, extraction: Extraction, today: dt.date) -> Report:
    report = Report()
    pasted = _PastedText(text)

    def block(i, msg):
        report.problems.append(Problem(BLOCK, msg, i))

    def warn(i, msg, kind=''):
        report.problems.append(Problem(WARN, msg, i, kind or msg))

    events = extraction.events
    if not events:
        block(None, 'The model found no events in the text.')

    seen: dict[tuple[str, str], int] = {}
    for i, ev in enumerate(events):
        src = clean(ev.source)

        # The source text has to be in what was pasted.
        spans = pasted.locate(ev.source)
        if spans is None:
            block(i, 'Its source text is not in what you pasted, so the model may have made it up.')

        # The date has to be real.
        try:
            date = dt.date.fromisoformat(ev.date)
        except ValueError:
            block(i, f'"{ev.date}" is not a real date.')
            date = None

        start, end = _parse_time(ev.start), _parse_time(ev.end)
        if start is None or end is None:
            block(i, f'The time "{ev.start}-{ev.end}" is not in HH:MM form.')

        if date is not None and spans is not None:
            # The month has to be in the source, or in the heading above it.
            names = months_in(src)
            numeric = [(int(d), int(m), y) for d, m, y in _NUMDATE_RE.findall(src) if 1 <= int(m) <= 12 and 1 <= int(d) <= 31]
            if names or numeric:
                month_ok = date.month in names or any(m == date.month for _, m, _ in numeric)
                where = 'line'
            else:
                heading = set().union(*(pasted.heading_months(a) for a, _ in spans))
                month_ok = date.month in heading
                where = 'line or the heading above it'
            if not month_ok:
                block(i, f'{MONTH_ABBR[date.month]} is not the month in the {where}.')

            # If the source names a year, it has to match.
            years = {int(y) for y in _YEAR_RE.findall(src)}
            years |= {int(y) + (2000 if len(y) == 2 else 0) for _, _, y in numeric if y}
            if years and date.year not in years:
                block(i, f'The year {date.year} does not match the line ({", ".join(map(str, sorted(years)))}).')

            # The day number has to be in the source. Every date is written out; there are no
            # "every Tuesday" patterns to expand.
            if not _day_present(date.day, src):
                block(i, f'The day number {date.day} is not in the line.')
            else:
                weekdays = weekdays_in(src)
                if weekdays and date.weekday() not in weekdays:
                    names = '/'.join(WEEKDAY_ABBR[d] for d in sorted(weekdays))
                    warn(i, f'The line says {names}, but {date.day} {MONTH_ABBR[date.month]} {date.year} '
                            f'is a {WEEKDAY_ABBR[date.weekday()]}. Wrong year?')

        if date is not None:
            if not (today - dt.timedelta(days=7) <= date <= _add_months(today, 18)):
                warn(i, 'The date is more than a week ago or over 18 months away. Wrong year?', 'range')
            key = (ev.date, ev.start)
            if key in seen:
                warn(i, f'Same date and start time as row {seen[key] + 1}. Duplicate?')
            else:
                seen[key] = i

        if start is not None and end is not None:
            if start >= end:
                warn(i, 'It ends before it starts. It will be saved as ending the next day.')
            if not (dt.time(7) <= start) or not (dt.time(7) <= end):
                warn(i, 'The time is before 7am.', 'early')
            options = times_in(src)
            if ev.start not in options:
                warn(i, f'The start time {ev.start} is not in the line.')
            if ev.end not in options:
                report.problems.append(Problem(WARN, f'The end time {ev.end} is not in the line, so it was '
                                                     'assumed.', i, 'end-assumed'))
            if start.hour >= 12 and not _HAS_AMPM_RE.search(src) and not _is_24_hour(src):
                warn(i, 'The line has no am/pm, so the time was read as afternoon or evening.', 'ampm')

    # A line with two calls on one day ("2-5pm & 6pm - 9pm") should make two events that day.
    groups: dict[tuple[str, str], list[int]] = {}
    for i, ev in enumerate(events):
        groups.setdefault((squash(ev.source), ev.date), []).append(i)
    for rows in groups.values():
        slots = time_slots(clean(events[rows[0]].source))
        if len(rows) < slots:
            made = f'{len(rows)} event' + ('s' if len(rows) > 1 else '')
            warn(rows[0], f'The line has {slots} times but made {made} on this day. Two calls merged into one?')

    # Every line that looks like a date or time should have made an event or be listed as unclear.
    for line in missed_lines(text, extraction):
        warn(None, f'This line made no event: "{line}"', 'skipped')

    for item in extraction.unclear:
        warn(None, f'The model could not read this line: "{item.strip()}"', 'unclear')

    return report


# ---------- the preview table ----------

def _rows_text(numbers: list[int]) -> str:
    """[1, 2, 3, 5] -> "1-3, 5" """
    parts, start = [], None
    for k, n in enumerate(numbers):
        if start is None:
            start = n
        if k + 1 == len(numbers) or numbers[k + 1] != n + 1:
            parts.append(f'{start}' if start == n else f'{start}-{n}')
            start = None
    return ', '.join(parts)


def _fit(s: str, width: int) -> str:
    return s if len(s) <= width else s[:max(width - 1, 0)] + '…'


def _date_label(ev: Event) -> str:
    try:
        d = dt.date.fromisoformat(ev.date)
    except ValueError:
        return ev.date
    return f'{WEEKDAY_ABBR[d.weekday()]} {d.day:>2} {MONTH_ABBR[d.month]} {d.year}'


def preview(extraction: Extraction, report: Report, width: int | None = None) -> str:
    width = width or shutil.get_terminal_size((120, 30)).columns
    events = extraction.events
    rows = []
    for i, ev in enumerate(events):
        mark = '!' if report.flagged(i) else ' '
        rows.append((mark, str(i + 1), _date_label(ev), f'{ev.start}-{ev.end}', ev.type,
                     ' / '.join(' '.join(part.split()) for part in ev.source.splitlines() if part.strip())))
    header = (' ', '#', 'Date', 'Time', 'Type', 'From the text')
    cols = len(header) - 1
    widths = [max(len(r[c]) for r in rows + [header]) for c in range(cols)]
    used = sum(widths) + 2 * cols
    src_width = max(width - used - 1, 20)

    def fmt(r):
        cells = [r[c].ljust(widths[c]) for c in range(cols)]
        cells[1] = r[1].rjust(widths[1])
        return '  '.join(cells + [_fit(r[cols], src_width)]).rstrip()

    out = [fmt(header), fmt(tuple('-' * w for w in widths) + ('-' * min(src_width, 40),))]
    out += [fmt(r) for r in rows]

    footer = []
    for level, title in ((BLOCK, 'Stopped by these problems'), (WARN, 'Warnings')):
        grouped: dict[str, list[Problem]] = {}
        for p in report.problems:
            if p.level == level:
                grouped.setdefault(p.kind or p.message, []).append(p)
        if not grouped:
            continue
        footer.append(f'{title}:')
        for probs in grouped.values():
            numbers = sorted({p.event + 1 for p in probs if p.event is not None})
            if not numbers:
                footer.extend(f'  - {p.message}' for p in probs)
            elif len({p.message for p in probs}) == 1:
                label = 'Row' if len(numbers) == 1 else 'Rows'
                footer.append(f'  - {label} {_rows_text(numbers)}: {probs[0].message}')
            else:
                footer.extend(f'  - Row {p.event + 1}: {p.message}' for p in probs)
    if footer:
        out += [''] + footer
    return '\n'.join(out)
