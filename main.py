"""Paste a schedule, get Google Calendar events.

    python main.py                       # reads the schedule from the clipboard
    python main.py --file schedule.txt   # reads it from a file
    python main.py --dry-run             # shows the preview, adds nothing, no Google sign-in

How it works is in PLAN.md.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import shutil
import sys
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.chdir(HERE)   # calApi.py reads credentials.json and token.json from the current folder

from checks import preview, review  # noqa: E402
from extract import (ExtractionError, SetupError, ensure_model, ensure_ollama, extract,  # noqa: E402
                     load_config, unload)

TIMEZONE = 'Australia/Melbourne'
PREVIEW_LINES = 5


class Stop(Exception):
    """Ends the run with a message and nothing added."""


# ---------- input ----------

def read_clipboard() -> str:
    try:
        import tkinter
        root = tkinter.Tk()
        root.withdraw()
        try:
            return root.clipboard_get()
        finally:
            root.destroy()
    except Exception as e:
        raise Stop(f'Could not read text from the clipboard ({e}).\n'
                   'Copy the schedule text first, or save it to a file and run: python main.py --file schedule.txt')


def read_input(args) -> str:
    if args.file:
        path = Path(args.file)
        if not path.exists():
            raise Stop(f'{path} does not exist.')
        text, where = path.read_text(encoding='utf-8-sig'), str(path)
    else:
        text, where = read_clipboard(), 'the clipboard'
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    lines = [line for line in text.split('\n') if line.strip()]
    if not lines:
        raise Stop(f'There is no text in {where}. Copy the schedule first.')

    width = shutil.get_terminal_size((100, 30)).columns - 4
    print(f'Read {len(lines)} lines from {where}. The first few:')
    for line in lines[:PREVIEW_LINES]:
        line = ' '.join(line.split())
        print(f'  | {line if len(line) <= width else line[:width - 1] + "…"}')
    if len(lines) > PREVIEW_LINES:
        print(f'  | ... and {len(lines) - PREVIEW_LINES} more')
    print('(If that is the wrong text, press Ctrl+C, copy the schedule, and run this again.)\n')
    return text


def ask(prompt: str) -> str:
    try:
        return input(prompt).strip().lstrip('﻿').strip()
    except EOFError:
        return ''


# ---------- Google ----------

def sign_in():
    """Returns a Calendar service. Prints the real error if sign-in fails."""
    try:
        from google.auth.exceptions import RefreshError
        from calApi import googleAuth
    except ImportError as e:
        raise SetupError(f'A Google package is missing ({e}). Run setup.bat.') from e
    if not Path('credentials.json').exists():
        raise SetupError('credentials.json is missing. Get it from whoever set this up and put it next to main.py.')
    print('Signing in to Google...')
    try:
        return googleAuth()
    except RefreshError as e:
        print(f'\nGoogle sign-in failed: {e}')
        print('The saved sign-in (token.json) has expired or been revoked. While the Google app is in '
              '"Testing" status, this happens every 7 days.')
        if ask('Delete token.json and sign in again in the browser now? [Y/n] ').lower() in ('', 'y', 'yes'):
            Path('token.json').unlink(missing_ok=True)
            return googleAuth()
        raise Stop('Not signed in, so nothing was added.')


def build_event(name: str, ev) -> dict:
    import pytz
    from eventor import eventCreator

    day = dt.date.fromisoformat(ev.date)
    body = eventCreator(name, ev.type, str(day.year), f'{day.month:02d}', f'{day.day:02d}', ev.start, ev.end)

    # eventor.py works out the UTC offset at midnight, which is an hour out on the two days a year the
    # clocks change. Set both times from the actual local time instead. An end at or before the start
    # means the event runs past midnight.
    tz = pytz.timezone(TIMEZONE)
    start = dt.datetime.combine(day, dt.time.fromisoformat(ev.start))
    end = dt.datetime.combine(day, dt.time.fromisoformat(ev.end))
    if end <= start:
        end += dt.timedelta(days=1)
    body['start'] = {'dateTime': tz.localize(start).isoformat(), 'timeZone': TIMEZONE}
    body['end'] = {'dateTime': tz.localize(end).isoformat(), 'timeZone': TIMEZONE}
    return body


def insert_all(service, name: str, events) -> str | None:
    """Adds the events one by one. Returns the calendar's account email, if Google sent it back."""
    from googleapiclient.errors import HttpError

    account = None
    for n, ev in enumerate(events, 1):
        try:
            created = service.events().insert(calendarId='primary', body=build_event(name, ev)).execute()
        except HttpError as e:
            print(f'\nGoogle refused event {n} ({ev.date} {ev.start}): {e}')
            raise Stop(f'{n - 1} of {len(events)} events were added before this one. Check the calendar '
                       'before running again, or those will be added twice.')
        account = account or (created.get('creator') or {}).get('email')
        print(f'  Added {n}/{len(events)}: {ev.date} {ev.start}-{ev.end} {ev.type}')
    return account


def open_calendar(first_date: str, account: str | None) -> None:
    d = dt.date.fromisoformat(first_date)
    url = f'https://calendar.google.com/calendar/r/month/{d.year}/{d.month}/{d.day}'
    if account:
        url += f'?authuser={account}'   # opens the account the events went to, on either PC
    webbrowser.open_new_tab(url)


# ---------- the run ----------

def run(args) -> int:
    model = load_config()['model']
    today = dt.date.today()

    text = read_input(args)
    name = ''
    while not name:
        name = ask('Event name (for example La Bohème): ')
    service = None if args.dry_run else sign_in()

    ensure_ollama()
    ensure_model(model)
    print(f'\nReading the dates with {model}. This takes a few seconds...')
    try:
        raw = extract(text, today, model)
    finally:
        unload(model)    # frees the graphics memory, even after an error or Ctrl+C
    events, report = review(text, raw, today)

    print()
    print(preview(events, report))
    print()

    if report.blocks:
        print('Stopped: nothing was added to your calendar.')
        print('Fix the problem lines in the text (or remove them), then run this again.')
        return 1
    sample = events.events[0]
    print(f'Events will be named like: {build_event(name, sample)["summary"]}')
    if args.dry_run:
        print('Dry run: nothing was added.')
        return 0

    n = len(events.events)
    if ask(f'Insert {n} event{"s" if n != 1 else ""}? [y/N] ').lower() not in ('y', 'yes'):
        print('Cancelled. Nothing was added.')
        return 0
    account = insert_all(service, name, events.events)
    print(f'\nAll {n} events were added.')
    open_calendar(min(e.date for e in events.events), account)
    return 0


def main() -> int:
    sys.stdout.reconfigure(errors='replace')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--file', help='read the schedule from this text file instead of the clipboard')
    parser.add_argument('--dry-run', action='store_true', help='show the preview but add nothing')
    args = parser.parse_args()
    try:
        return run(args)
    except KeyboardInterrupt:
        print('\nStopped.')
        return 1
    except Stop as e:
        print(f'\n{e}')
        return 1
    except SetupError as e:
        print(f'\nSetup problem: {e}')
        return 1
    except ExtractionError as e:
        print(f'\nThe AI model could not read the schedule: {e}\nNothing was added.')
        return 1
    except Exception as e:
        # Show the real error rather than guessing at a cause.
        print(f'\nSomething went wrong: {type(e).__name__}: {e}')
        raise


if __name__ == '__main__':
    sys.exit(main())
