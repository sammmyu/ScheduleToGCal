# Schedule to Calendar

Paste a rehearsal schedule as plain text and get Google Calendar events. A small free AI model runs on your own PC through Ollama, and plain code checks its answer before anything is added to your calendar. You approve a preview table before anything is inserted.

How it's built and what's left is in [PLAN.md](PLAN.md).

## First-time setup

Do this once per PC. Run the commands in PowerShell.

1. **Install Python 3.10 or newer** from [python.org](https://www.python.org/downloads/windows/). In the installer, tick **Add python.exe to PATH**, and keep **tcl/tk** ticked (the script uses it to read the clipboard).

2. **Install Ollama** from [ollama.com/download](https://ollama.com/download). It runs the AI model on your PC and starts with Windows.

3. **Get the code:**

   ```powershell
   git clone https://github.com/sammmyu/ScheduleToGCal.git
   ```

   ```powershell
   cd ScheduleToGCal
   ```

4. **Install the Python packages:**

   ```powershell
   py -m pip install -r requirements.txt
   ```

5. **Download the AI model** (about 2.5 GB, once). This is the model named in `config.json`:

   ```powershell
   ollama pull qwen3:4b-instruct-2507-q4_K_M
   ```

6. **Get `credentials.json`** and put it in the project folder. It isn't in the repo because it's a secret. If you don't have one, make it in the [Google Cloud Console](https://console.cloud.google.com/):
   1. Create a project, then enable the **Google Calendar API** for it.
   2. Under **OAuth consent screen**, choose **External**, and add your Gmail address under **Test users**.
   3. Under **Credentials**, create an **OAuth client ID** of type **Desktop app**, download the JSON, and rename it to `credentials.json`.

7. **Sign in to Google.** Your browser opens. Pick the account whose calendar should get the events. If Google says it "hasn't verified this app", click **Continue**.

   ```powershell
   py -c "from calApi import googleAuth; googleAuth()"
   ```

   This saves `token.json` in the project folder. While the Google app is in **Testing** status, the sign-in expires after 7 days. The script then offers to sign you in again.

## Running it

1. Copy the schedule text from the email, website or PDF.
2. In the project folder, run:

   ```powershell
   py main.py
   ```

3. Check that the first few lines it shows are your schedule, then type the event name (for example `La Bohème`).
4. Check the table of dates, times and types. Rows marked `!` have a warning listed under the table.
5. Type `y` to add the events. Anything else cancels, and nothing is added. Google Calendar then opens at the first event.

The AI model is unloaded when the run ends, so your graphics card's memory is free again.

Other ways to run it:

| Command | What it does |
| --- | --- |
| `py main.py` | Reads the schedule from the clipboard |
| `py main.py --file schedule.txt` | Reads it from a text file instead |
| `py main.py --dry-run` | Shows the table but adds nothing, and skips the Google sign-in |

## Tests

| Command | What it does |
| --- | --- |
| `py -m unittest discover tests` | Fast tests of the checks and the event builder, with no model needed |
| `py tests\run_cases.py` | Runs the model on every schedule in `tests/cases` and compares the result with the right answers |
| `py tests\run_cases.py --model gemma3:4b` | The same, with another model (download it first with `ollama pull`) |

## One-click setup instead

`setup.bat` does steps 1, 2, 4, 5 and 7 for you, and checks that the model runs on the graphics card. It installs the packages into a `.venv` folder rather than your own Python, and then `run.bat` runs the script from there. The step-by-step guide is in [SETUP.md](SETUP.md).

## Files

| File | What it does |
| --- | --- |
| `main.py` | The run: input, model, checks, preview, y/n, insert |
| `extract.py` | Talks to Ollama: the prompt, the worked examples, the JSON format |
| `checks.py` | Plain-code checks and fixes on the model's answer, and the preview table |
| `config.json` | The AI model to use |
| `calApi.py`, `eventor.py` | Google sign-in and the calendar event, copied unchanged from the old script |
| `tests/cases/` | Test schedules (`.txt`) with their right answers (`.json`) |
| `setup.bat`, `setup.ps1`, `run.bat` | The one-click setup and run, using `.venv` |
