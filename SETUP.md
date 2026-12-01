# Setup guide

You do this once per PC. Most of the time is waiting for downloads (a few GB in total).

## Before you start

- A Windows 10 or 11 PC with internet.
- The project folder and `credentials.json`, from whoever set this up.
- Whoever set this up has added your Google account as a **test user**. If they haven't, Google blocks the sign-in in step 5.

## Steps

1. **Unzip the folder** somewhere easy, like Documents. Right-click the zip → **Extract All** → **Extract**.
2. **Put `credentials.json` in that folder**, next to `setup.bat`.
3. **Double-click `setup.bat`.**
   - If a blue "Windows protected your PC" box appears, click **More info** → **Run anyway**.
   - If Windows asks "Do you want to allow this app to make changes?", click **Yes**.
4. **Wait.** A black window works through steps `[1/6]` to `[6/6]`.
   - Green `OK` means that step is done.
   - Yellow `TODO` is information. You don't need to do anything.
   - Red means something needs fixing; see the table at the end.
   - The AI model download is the slow part. Leave the window open.
5. **Sign in to Google** when your browser opens. Pick the account whose calendar should get the events.
   - If you see "Google hasn't verified this app", click **Continue**. It's your own copy of the app, not a public one.
   - Allow calendar access if asked, then click **Continue**.
   - When the page says "The authentication flow has completed", close the tab.
6. The window says **All done**. Press any key to close it.

You can run `setup.bat` again at any time. It skips what's already done and fixes what's missing.

## Using it

1. Copy the schedule text from the email, website or PDF.
2. Double-click `run.bat`.
3. Type the event name (for example `La Bohème`) and press Enter.
4. Check the table of dates and times. Type `y` and press Enter to add them to your calendar. Press Enter on its own to cancel.
5. Google Calendar opens in your browser.

When it finishes, the script unloads the AI model, so your graphics card's memory is free again for games or anything else.

## The AI model

- **Which one:** `qwen3:4b-instruct-2507-q4_K_M`, about 2.5 GB. Its page is [ollama.com/library/qwen3](https://ollama.com/library/qwen3); the **Tags** tab lists every version with its size.
- **Where it's stored:** `C:\Users\<your name>\.ollama\models`
- **Switching to another model:**
  1. Open `config.json` in Notepad.
  2. Change the `"model"` name to a tag from [ollama.com/library](https://ollama.com/library), for example `gemma3:4b` (3.4 GB).
  3. Save, then run `setup.bat` again. It downloads the new model.

  On a graphics card with 8 GB of memory, stay at roughly 5 GB or under.
- **Deleting a model you no longer use:** open PowerShell and run `ollama rm <model name>`.

## If something goes wrong

| What you see | What to do |
| --- | --- |
| "winget is not available", and a download page opens | Install from that page. For Python, tick **Add python.exe to PATH**. Then run `setup.bat` again |
| The model download stopped partway | Run `setup.bat` again. It carries on from where it stopped |
| "Runs on the processor, not the graphics card" | It still works, just slower. Update the graphics driver (AMD: amd.com/support; NVIDIA: the NVIDIA app), restart, and run `setup.bat` again |
| Google says "Access blocked" or "has not completed the Google verification process" | Your account isn't a test user yet. Ask whoever set this up to add it |
| "credentials.json is missing" | Ask for the file and put it next to `setup.bat` |
| Sign-in stops working after about a week | Delete `token.json` from the folder and run `setup.bat` again |
| Anything else in red | Screenshot the window and send it to whoever set this up |

## For whoever sets this up

- **Add the user as a test user:** Google Cloud Console → OAuth consent screen (Audience) → **Test users** → add their Gmail address. Publishing the app to Production removes both this step and the 7-day sign-in expiry.
- **Send `credentials.json` privately.** Don't put it in a zip you share publicly, and never commit it (it's already in `.gitignore`).
- **Check without changing anything:** run `setup.bat -CheckOnly` to see what is installed and what setup would do.
