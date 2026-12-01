"""Turns pasted schedule text into events, using a local model running in Ollama."""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ValidationError

HERE = Path(__file__).resolve().parent
OLLAMA_URL = 'http://localhost:11434'
SEED = 42
MAX_OUTPUT_TOKENS = 8192

TYPES = ('Rehearsal', 'Performance', 'Sitzprobe', 'Dress Rehearsal', 'Sound Check', 'Concert')
EventType = Literal['Rehearsal', 'Performance', 'Sitzprobe', 'Dress Rehearsal', 'Sound Check', 'Concert']

MONTH_NAMES = ['', 'January', 'February', 'March', 'April', 'May', 'June', 'July',
               'August', 'September', 'October', 'November', 'December']
MONTH_ABBR = ['', 'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
WEEKDAY_NAMES = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
WEEKDAY_ABBR = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']


class Event(BaseModel):
    source: str
    date: str
    start: str
    end: str
    type: EventType


class Extraction(BaseModel):
    events: list[Event]
    unclear: list[str]


class SetupError(Exception):
    """Something is missing that setup.bat installs."""


class ExtractionError(Exception):
    """The model ran but its reply could not be used."""


# ---------- config and Ollama ----------

def load_config() -> dict:
    path = HERE / 'config.json'
    if not path.exists():
        raise SetupError('config.json is missing. Run setup.bat.')
    return json.loads(path.read_text(encoding='utf-8'))


def _client():
    try:
        import ollama
    except ImportError as e:
        raise SetupError(f'The ollama Python package is missing ({e}). Run setup.bat.') from e
    return ollama.Client(host=OLLAMA_URL, timeout=600)


def ollama_up() -> bool:
    try:
        with urllib.request.urlopen(f'{OLLAMA_URL}/api/version', timeout=3):
            return True
    except OSError:
        return False


def _find_ollama() -> str | None:
    found = shutil.which('ollama')
    if found:
        return found
    default = Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs' / 'Ollama' / 'ollama.exe'
    return str(default) if default.exists() else None


def ensure_ollama() -> None:
    """Starts Ollama in the background if it isn't running."""
    if ollama_up():
        return
    exe = _find_ollama()
    if not exe:
        raise SetupError('Ollama is not installed. Run setup.bat.')
    print('Starting Ollama...')
    flags = 0
    if os.name == 'nt':
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([exe, 'serve'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, creationflags=flags, close_fds=True)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if ollama_up():
            return
        time.sleep(0.5)
    raise SetupError('Ollama did not start within 30 seconds. Restart the PC, or run setup.bat.')


def ensure_model(model: str) -> None:
    names = {m.model for m in _client().list().models}
    if model not in names and f'{model}:latest' not in names:
        raise SetupError(f'The AI model {model} is not downloaded yet. Run setup.bat.')


def unload(model: str) -> None:
    """Asks Ollama to free the model's graphics memory now. Never raises."""
    if not ollama_up():
        return
    try:
        _client().generate(model=model, prompt='', keep_alive=0)
    except Exception:
        pass


# ---------- the prompt ----------

def _add_months(year: int, month: int, k: int) -> tuple[int, int]:
    m0 = month - 1 + k
    return year + m0 // 12, m0 % 12 + 1


def _ordinal(n: int) -> str:
    suffix = 'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')
    return f'{n}{suffix}'


def _ev(source, date, start, end, type_):
    return {'source': source, 'date': date.isoformat(), 'start': start, 'end': end, 'type': type_}


def examples(today: dt.date) -> list[tuple[str, dict]]:
    """Worked examples in the styles of the test set, but not the test set's own lines. Dates are
    worked out from today so that they follow the 'no year means the next one' rule."""
    out = []

    # Email: several dates on one line with no year, evening times, and a dated performance.
    y, m = _add_months(today.year, today.month, 2)
    line1 = f'Rehearsals are 5, 7 and 12 {MONTH_ABBR[m]} at 7:30-10:30 (Act 1 music).'
    line2 = f'20 {MONTH_NAMES[m]} {y} - 1pm - 4:30pm - Perf 1'
    line3 = f'27 {MONTH_ABBR[m]} 7-10pm'
    text = f'Hi all,\n{line1}\n{line2}\n{line3}\nThanks, Alex'
    events = [_ev(line1, dt.date(y, m, d), '19:30', '22:30', 'Rehearsal') for d in (5, 7, 12)]
    events.append(_ev(line2, dt.date(y, m, 20), '13:00', '16:30', 'Performance'))
    events.append(_ev(line3, dt.date(y, m, 27), '19:00', '22:00', 'Rehearsal'))
    out.append((text, {'events': events, 'unclear': []}))

    # Month heading with day numbers under it, a daytime range without am/pm, and a line with no exact date.
    y, m = _add_months(today.year, today.month, 4)
    mon = next(d for d in range(3, 10) if dt.date(y, m, d).weekday() == 0)
    sat = next(d for d in range(10, 17) if dt.date(y, m, d).weekday() == 5)
    line1 = f'Mon {_ordinal(mon)} 7-10pm Chorus'
    line2 = f'Sat {_ordinal(sat)} 10:00 - 1:00 Sound check'
    line3 = 'Extra call around the 25th, time TBC'
    text = '\n'.join([MONTH_NAMES[m].upper(), line1, line2, line3])
    events = [_ev(line1, dt.date(y, m, mon), '19:00', '22:00', 'Rehearsal'),
              _ev(line2, dt.date(y, m, sat), '10:00', '13:00', 'Sound Check')]
    out.append((text, {'events': events, 'unclear': [line3]}))

    # PDF copy: date, time and description each on their own line.
    y, m = _add_months(today.year, today.month, 6)
    blocks, events = [], []
    for d, times, start, end, desc, type_ in (
            (8, '6:30 – 9:30', '18:30', '21:30', 'Sitz with orchestra', 'Sitzprobe'),
            (10, '1:00 – 4:00', '13:00', '16:00', 'Run Act 3', 'Rehearsal'),
            (11, '6:30 – 9:30', '18:30', '21:30', 'Final dress', 'Dress Rehearsal')):
        day = dt.date(y, m, d)
        block = f'{WEEKDAY_ABBR[day.weekday()]} {d} {MONTH_ABBR[m]}\n{times}\n{desc}'
        blocks.append(block)
        events.append(_ev(block, day, start, end, type_))
    out.append(('Week 1\n' + '\n\n'.join(blocks), {'events': events, 'unclear': []}))

    # Table from a web page: numeric dates (day first), dotted times.
    y, m = _add_months(today.year, today.month, 7)
    rows, events = [], []
    for d, times, desc, start, end, type_ in (
            (4, '6.00pm – 9.00pm', 'Run-through', '18:00', '21:00', 'Rehearsal'),
            (6, '7.30pm – 10.00pm', 'Gala concert', '19:30', '22:00', 'Concert')):
        day = dt.date(y, m, d)
        row = f'{d:02d}/{m:02d}/{y}\t{WEEKDAY_ABBR[day.weekday()]}\t{times}\t{desc}'
        rows.append(row)
        events.append(_ev(row, day, start, end, type_))
    out.append(('Date\tDay\tTime\tEvent\n' + '\n'.join(rows), {'events': events, 'unclear': []}))

    # Two calls on one line, a time shared by the dates under it, and a double call.
    y, m = _add_months(today.year, today.month, 9)
    tue = next(d for d in range(1, 8) if dt.date(y, m, d).weekday() == 1)
    mon = MONTH_ABBR[m]
    show = f'Sat {tue + 11} {mon}: sound check 10.30am, show at 1pm'
    shared = 'Rehearsals all run 7-9.30pm:'
    reh1, reh2 = f'Tue {tue} {mon}', f'Thu {tue + 2} {mon} - chorus only'
    double = f'Sun {tue + 5} {mon} 11am-1pm & 2pm - 4.30pm double call'
    text = '\n'.join([show, '', shared, reh1, reh2, double])
    events = [_ev(show, dt.date(y, m, tue + 11), '10:30', '13:00', 'Sound Check'),
              _ev(show, dt.date(y, m, tue + 11), '13:00', '16:00', 'Performance'),
              _ev(f'{shared}\n{reh1}', dt.date(y, m, tue), '19:00', '21:30', 'Rehearsal'),
              _ev(f'{shared}\n{reh2}', dt.date(y, m, tue + 2), '19:00', '21:30', 'Rehearsal'),
              _ev(double, dt.date(y, m, tue + 5), '11:00', '13:00', 'Rehearsal'),
              _ev(double, dt.date(y, m, tue + 5), '14:00', '16:30', 'Rehearsal')]
    out.append((text, {'events': events, 'unclear': []}))

    return out


SYSTEM_PROMPT = """You read rehearsal and performance schedules and list every event in them as JSON.

Today is {today}.

Reply with JSON: {{"events": [...], "unclear": [...]}}

Each event has:
- "source": the text this event came from, copied character for character from the schedule, typos included. If its date, time and description are on separate lines, copy each of those lines, separated by "\\n". If its time comes from a line that covers several dates, such as "All rehearsals are 7-10pm", copy that line too.
- "date": YYYY-MM-DD.
- "start" and "end": 24-hour time, HH:MM.
- "type": Rehearsal, Performance, Sitzprobe, Dress Rehearsal, Sound Check or Concert.

Rules:
1. Dates are Australian: the day comes before the month. 04/02/2027 is 4 February 2027.
2. A date with no year is the next time that date comes around, on or after today. A year in a heading or subject line applies to the dates under it.
3. A month on its own line is a heading: it applies to the dates under it.
4. Times without am or pm are afternoon or evening: 7:30 - 10:30 is 19:30 to 22:30, and 2:00 - 4:00 is 14:00 to 16:00. If only the end has am or pm, it applies to the start too: 7-9:30pm is 19:00 to 21:30. One exception: when reading both times as pm would make the event end before it starts, the start is in the morning. 10:00 - 1:00 is 10:00 to 13:00.
5. If there is no end time, end 3 hours after the start, or when the next event that day starts, if that is sooner. Never make the end the same as the start.
6. One line can hold several events. "5, 7 and 12 March" is three events, one per date. Two calls on the same day are two events, even on one line: "11am-1pm & 2pm - 4.30pm" is 11:00 to 13:00 and 14:00 to 16:30. A sound check followed by a show or concert is a Sound Check event and a separate Performance or Concert event.
7. The type comes only from the words in this event's own text. Sitz or Sitzprobe: Sitzprobe. Dress, Final dress or Dress rehearsal: Dress Rehearsal. Sound check: Sound Check. Concert: Concert. Perf, Performance, Show, Opening night, Closing night or Matinee: Performance. If none of these words is in the event's text, the type is Rehearsal, whatever the time of day.
8. Never invent or guess a date or a time. If a line mentions a date but you can't tell exactly which day it is, copy the line into "unclear" instead of making an event.
9. Skip text that is not an event: greetings, sign-offs, phone numbers, ticket information."""


def _long_date(d: dt.date) -> str:
    return f'{WEEKDAY_NAMES[d.weekday()]} {d.day} {MONTH_NAMES[d.month]} {d.year}'


def build_messages(text: str, today: dt.date) -> list[dict]:
    messages = [{'role': 'system', 'content': SYSTEM_PROMPT.format(today=_long_date(today))}]
    for ex_text, ex_reply in examples(today):
        messages.append({'role': 'user', 'content': f'Schedule:\n{ex_text}'})
        messages.append({'role': 'assistant', 'content': json.dumps(ex_reply, ensure_ascii=False)})
    messages.append({'role': 'user', 'content': f'Schedule:\n{text.strip()}'})
    return messages


def _context_size(messages: list[dict]) -> int:
    # About 3 characters per token is a safe overestimate for this kind of text.
    needed = sum(len(m['content']) for m in messages) // 3 + MAX_OUTPUT_TOKENS
    size = 16384
    while size < needed:
        size *= 2
    return size


# ---------- the request ----------

MISSED_PROMPT = """These lines made no event:
{lines}

List the events in these lines only, using the rest of the schedule for headings, years and shared times. If a line has no exact date, put it in "unclear"."""


def extract(text: str, today: dt.date, model: str, keep_alive: float | str = 0) -> Extraction:
    """Sends the schedule to the model and returns its events. keep_alive=0 unloads
    the model as soon as it replies; the test runner passes a longer value to keep it loaded
    between cases.

    A small model sometimes skips a line. If the first answer leaves out a line that looks like a
    date or time, the model is asked once more about just those lines, and any new events are added."""
    from checks import missed_lines   # checks.py imports this module, so this import waits until here

    messages = build_messages(text, today)
    first, content = _ask(messages, model, keep_alive)
    events, unclear = list(first.events), list(first.unclear)

    missed = missed_lines(text, first)
    if missed:
        follow_up = messages + [{'role': 'assistant', 'content': content},
                                {'role': 'user', 'content': MISSED_PROMPT.format(lines='\n'.join(missed))}]
        more, _ = _ask(follow_up, model, keep_alive)
        have = {(e.date, e.start, e.end, e.type) for e in events}
        events += [e for e in more.events if (e.date, e.start, e.end, e.type) not in have]
        unclear += [u for u in more.unclear if u not in unclear]

    return Extraction(events=events, unclear=unclear)


def _ask(messages: list[dict], model: str, keep_alive: float | str) -> tuple[Extraction, str]:
    import ollama

    try:
        response = _client().chat(
            model=model,
            messages=messages,
            format=Extraction.model_json_schema(),
            options={'temperature': 0, 'seed': SEED, 'num_ctx': _context_size(messages),
                     'num_predict': MAX_OUTPUT_TOKENS},
            keep_alive=keep_alive,
        )
    except ollama.ResponseError as e:
        if e.status_code == 404:
            raise SetupError(f'The AI model {model} is not downloaded yet. Run setup.bat.') from e
        raise ExtractionError(f'Ollama returned an error: {e.error}') from e

    content = response.message.content or ''
    if response.done_reason == 'length':
        raise ExtractionError('The model ran out of room before finishing its answer. Try pasting the '
                              'schedule in two halves.')
    try:
        return Extraction.model_validate_json(content), content
    except ValidationError as e:
        raise ExtractionError(f"The model's answer was not in the expected format:\n{e}\n\n"
                              f'Answer:\n{content[:2000]}') from e
