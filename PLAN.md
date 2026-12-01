# Plan: paste a schedule, get calendar events

As of 2026-11-22.

**Bottom line:** this is a new tool, separate from the old CSV + Gemini script (`AIPowerEventGen`), which stays as it is. A small free model runs locally through Ollama. You paste the schedule text exactly as you received it. The model turns it into events, plain code checks every event against the text you pasted, and you approve a preview before anything is inserted. The same build runs on both PCs.

## Goals for v1

- The schedule text goes in as received (email, website, copied from a PDF). No reformatting, no type codes.
- Nothing reaches the calendar without passing the checks and a y/n preview.
- On the same PC, the same text gives the same events every run.
- Free to run: no paid API, nothing beyond a Google account.
- Works on the main PC (RTX 3080) and the second PC (RX 9060 XT).
- Setup is one double-click (`setup.bat`), with a plain-English guide in [SETUP.md](SETUP.md).
- When a run ends, the model is unloaded and the graphics card's memory is free again. This applies whether the run finished, was cancelled, or crashed.

## How a run works

1. Copy the schedule text, then run the script (double-click `run.bat`, or `python main.py`).
2. The script reads the text from the clipboard and shows the first few lines so you know it read the right thing. `--file schedule.txt` reads a file instead.
3. Enter the event name, e.g. `La Bohème`.
4. The local model returns a list of events (see the next section).
5. The checks run. A hard failure stops the run, says which line caused it, and inserts nothing.
6. A preview table shows every event: date, weekday, start–end, type, and the line it came from. Warnings are marked.
7. `Insert 12 events? [y/N]`. Only `y` inserts. Then the calendar opens in the browser, as now.

## Reading the dates (extraction)

- **Runtime:** Ollama on `localhost:11434`. `setup.bat` installs Ollama and downloads the model. `main.py` starts Ollama if it isn't running. If anything else is missing, it says "run setup.bat".
- **Model:** pinned in `config.json`, the same on both PCs. Currently `qwen3:4b-instruct-2507-q4_K_M`: 2.5 GB, the instruct build with no thinking mode, and it fits in 8 GB of VRAM with room to spare. The backup candidate is `gemma3:4b` (3.4 GB). The test set decides (see build order); switching means changing `config.json` and re-running setup.
- **Freeing graphics memory after a run:**
  - Every request sends `keep_alive: 0`, so Ollama unloads the model as soon as it replies.
  - A `finally` block also sends Ollama's unload request (`{"model": …, "keep_alive": 0}` to `/api/generate`). That frees the memory after errors and Ctrl+C too.
  - The Ollama server itself keeps running in the background. Build step 4 checks in Task Manager that dedicated GPU memory drops back once a run ends.
- **Output format:** Ollama's JSON-schema mode (`format=`) so the reply is always valid JSON in this shape. Temperature 0 and a fixed seed.

  | Field | Example | Notes |
  | --- | --- | --- |
  | `source` | `18th September 2024 - 7:30 - 10:30 - Perf 2 Boheme` | the exact text this event came from |
  | `date` | `2024-09-18` | ISO date |
  | `start`, `end` | `19:30`, `22:30` | 24-hour time |
  | `type` | `Performance` | one of: Rehearsal, Performance, Sitzprobe, Dress Rehearsal, Sound Check, Concert |

  There are no notes. Event titles are just the event name and the type, e.g. `La Bohème - Performance`.

  The reply also has an `unclear` list for lines the model couldn't read with confidence. The script shows those lines rather than dropping them silently.
- **Prompt rules:**
  - Dates are Australian (day before month).
  - No year given means the next occurrence from today.
  - A time without am/pm is in the evening (the current rule).
  - A line can produce several events ("6, 8 and 13 Oct"). Every date is written out in the schedules, so there are no recurring patterns ("every Tue") to expand.
  - Two calls on one day are two events: a double call ("2-5pm & 6pm - 9pm"), or a sound check and then the concert.
  - A time given once for several dates ("All rehearsals will be from 7.30-10pm") applies to each, and that line goes into each event's `source`.
  - The type comes from the wording ("Perf", "Sitz", "Dress", "sound check", also "Opening night", "Matinee", "Concert"). Anything without a type word is a Rehearsal.
  - A daytime range with no am/pm that only makes sense across noon ("10:00 – 1:00") is 10am–1pm.
  - No end time means 3 hours, or until the next call that day if that is sooner.
  - Never invent a date; put the line in `unclear` instead.
  - The prompt includes 5 worked examples in the styles of the test set (email, month headings, PDF copy, web table, concert day with a double call), but not the test set's own lines or times, so the tests still measure something. Their dates are worked out from today. The model copies numbers from the examples when it is unsure, which is why they use times that don't appear in real schedules.
- **Rules enforced in code:** the model doesn't always follow the rules, so `checks.apply_rules` applies them after it replies, and each change shows as a warning in the preview:
  - a date whose line gives no year is the next one on or after today, unless the model's year appears somewhere in the pasted text, such as a subject line (once, the model put a whole schedule a year late, and the 18-month check can't catch that);
  - a time with no am/pm in the line can't be 1am–6am, so it moves to the afternoon (the model read "2:00 – 5:00" as 2am);
  - a start time that isn't in the line moves to the line's one time that no other event from that line or day starts at, if that time stands on its own rather than being a range; when it's unclear which time is meant, the start stays and the preview warns (the model read "12th December 4pm, Concert 6pm" as a sound check from 12:00 to 16:00);
  - a type other than Rehearsal needs its word in the line or in the heading of its paragraph (e.g. "Concerts (Ashworth Town Hall):"), otherwise it becomes Rehearsal (the model called plain evening lines Performances);
  - an end time that isn't in the line is taken from the line's range that starts at the same time ("2-5pm" ends at 17:00), otherwise it is 3 hours after the start, and in both cases no later than the next call that day starts (the model wrote equal start and end times, and copied end times from the examples);
- **Second pass for skipped lines:** if the answer leaves out a line that looks like a date or time, the model is asked once more about only those lines, and any new events are added. After the rules run, events are sorted into date order. The model once skipped "Tue 16th, Thu 18th 7:00-10:00 music rehearsals"; the second pass recovered it.
- **Repeatable vs identical:** the same text on the same PC gives the same output when the model starts fresh, as it does in every `main.py` run. The test runner keeps the model loaded between cases, and Ollama's reuse of the shared start of the prompt can change the model's slips slightly from run to run. The rules in code make the final events the same either way. Across the two PCs the GPU backends differ (CUDA vs Vulkan), so outputs can differ slightly. That's why the checks exist and why the test set must pass on both machines.

## Checks before anything is inserted

These are plain code with no AI involved, in `checks.py`.

| Check | On failure |
| --- | --- |
| `source` appears in the pasted text (ignoring case, spacing and dash style; a multi-line source is matched line by line) | block: the event is invented |
| The date is a real calendar date, and the times are HH:MM | block |
| The day number appears in `source` (not counting digits that are part of a time) | block |
| The month (name or day-first number) appears in `source`, or, if the line has no month, in the nearest month heading above it | block |
| If `source` names a year, it matches | block |
| If `source` names a weekday, it matches the date | warn: probably the wrong year |
| The date is between 7 days ago and 18 months ahead | warn: probably the wrong year |
| `start` is before `end`; both are 07:00 or later | warn. An end before the start is saved as ending the next day |
| `start` and `end` can be read from `source` | warn: the time was invented or assumed |
| A time with no am/pm in `source` became pm | warn, listed under the table but without a `!` on the row, since it applies to most rows |
| Every pasted line that looks like a date or time (a digit plus a month, weekday, ordinal or time) produced an event or appears in `unclear` | warn: a line was skipped |
| Two events have the same date and start | warn: duplicate |
| A line gives more separate times (ranges, or times on their own) than the events it made on that day | warn: two calls merged into one? |

Blocks stop the run. Warnings are shown in the preview, and you still decide y/n.

## Hardware

| | Main PC | Second PC |
| --- | --- | --- |
| GPU | RTX 3080, 10 GB | RX 9060 XT (comes in 8 GB and 16 GB; plan assumes 8 GB) |
| Ollama GPU path | CUDA. Listed as supported (compute capability 8.6) | Vulkan. Ollama's Windows ROCm list stops at the RX 7000 series, but Vulkan "is enabled by default" on Windows |
| Model | Same pinned model, about 3 GB | Same |
| Already installed | Ollama 0.30.7, starts with Windows (Startup shortcut); the pinned model; 32 GB RAM. `setup.bat` has run in full | Nothing confirmed |
| Measured | 100% GPU. Dedicated memory goes from about 2.1 GB to 6.2 GB during a run and back to 2.1 GB as soon as the model replies. 5–20 s per schedule | Not yet |

- **Check the GPU is used:** run `ollama ps` straight after a run. The PROCESSOR column should read `100% GPU`.
- **If the 9060 XT isn't picked up:** the model still runs on the CPU. It's slower, but a few lines of text are still usable. The first thing to try is updating the AMD driver.

Source: [Ollama GPU docs](https://docs.ollama.com/gpu)

## Setting up a PC

[SETUP.md](SETUP.md) is the step-by-step guide. `setup.bat` runs `setup.ps1`, which goes through six steps. Each one checks first and skips what's already done, so it's safe to run again.

1. **Python:** if it's missing, installs Python 3.12 with winget, per user, so no admin is needed.
2. **Packages:** creates `.venv` and installs `requirements.txt` into it.
3. **Ollama:** installs it with winget if it's missing (`Ollama.Ollama`).
4. **Ollama running:** starts it in the background if it isn't running.
5. **Model:** downloads the model named in `config.json`. Then it loads it once and reports whether it runs on the graphics card (from `size_vram` in `/api/ps`), and unloads it again.
6. **Google sign-in:** opens the browser to create `token.json`, if `credentials.json` is there.

If winget isn't available, setup opens the right download page and stops with instructions. `setup.bat -CheckOnly` reports everything without changing anything.

**Google sign-in on the second PC:** the user there signs in with their own account, which creates a separate `token.json`, and events go to that account's primary calendar.

- If the OAuth app is in **Testing** status, add that account under *Test users*, or Google refuses the sign-in.
- In Testing status, Google also expires refresh tokens after 7 days. That may be why "Delete token.json" keeps coming up. Publishing the app to Production stops the expiry.

## Lessons from the old script

The old script (`AIPowerEventGen/main.py`) stays as it is. The new one avoids its problems:

- Line 31 sends pandas' display version of the column, which cuts lines over 50 characters and keeps only 10 of any list over 60 rows. The new code sends the raw text.
- Lines 52–53 match types to events by position. The new code returns a type with each event.
- Line 40 strips code-fence characters off the reply by hand. JSON-schema mode replaces this.
- Line 13 catches every error silently and blames `token.json`. The new code prints the real error.

`calApi.py` (Google sign-in) and `eventor.py` (builds a calendar event) are copied from the old repo unchanged.

## Build order

0. **Setup script: done.** The full install has now run on the main PC: it created `.venv`, downloaded the model and confirmed it runs fully on the graphics card.
1. **Test set: done, 10 cases, 6 of them real.**
   - Real: `boheme_2024` and `october_no_year` are the old CSVs with the type codes removed. `console_copy_double_call` was copied from a browser console, so its lines end in "debugger eval code:1:108", and it has a double call. `sound_check_then_concert` has a sound check time and a concert time on one line ("12th December 4pm, Concert 6pm"). `numbered_calls` is a numbered list with uppercase PM, SOUNDCHECK and a venue. `concert_day_email` has a concert-day block, a time shared by all the rehearsal dates, and a typo ("ONCERT").
   - Its year is unknown (the weekdays fit 2021 and 2027), so it is read in May 2021. `numbered_calls` is read in July 2026, because its weekdays fit August 2026.
   - The other four are written to look like real ones: `messiah_email` (email with a subject-line year, "Mon 7, Wed 9 and Fri 11", a TBC line, a phone number), `pirates_month_headings` (month only in headings, no year), `orchestra_web_table` (tab-separated, day-first numeric dates, dotted times) and `traviata_pdf_copy` (date, time and description on separate lines). Swap in real emails and PDFs as they arrive. Each `.json` holds the date `today` the case is read on, so no-year cases stay stable. In the old CSV, 11 Oct was marked Sitzprobe and Performance by code, but the text itself has no type words, so the right answer by the rules is Rehearsal.
2. **`extract.py` and the model choice: done.** `qwen3:4b-instruct-2507-q4_K_M` passes 9/9 (with the code-enforced rules and the second pass above), and the same text gave identical output on repeat runs, so it stays pinned. `gemma3:4b` wasn't needed and hasn't been downloaded or tried.
3. **`checks.py` and the preview table: done.** `tests/test_checks.py` covers them without the model.
4. **`main.py`: done.** Clipboard input and `--file`, extraction, checks, preview, y/n and insert; `--dry-run` skips Google. The model is unloaded in a `finally` block, and GPU memory was confirmed to drop back (with `nvidia-smi`, the same number Task Manager shows). Other changes from the old script:
   - An expired `token.json` shows Google's real error and offers to delete it and sign in again.
   - Event times are worked out from the actual local time, since `eventor.py` is an hour out on the two days a year the clocks change.
   - The calendar opens at the month of the first event, in the account the events went to.
   - The dry run and the clipboard path were tested. **Inserting real events hasn't been tried yet.**
5. **Second PC: not started.** Install, confirm `100% GPU`, and run `tests\run_cases.py` there. It has to pass on that hardware too.
6. **`run.bat` and README: done.**

## Not in v1

- A GUI window. A terminal and `run.bat` are enough to start with.
- Screenshot or PDF input. That needs a vision model; worth a look later.
- Spotting events already in the calendar, or editing and deleting events.
- Calendar recurrence rules, and recurring patterns like "every Tuesday". Every date is listed in the schedules.
- Changing an event's type or time in the preview. If the text has no type word, the event is a Rehearsal.
- Time zones other than Melbourne.