# CrashDetector (pyRevit extension)

Find out why Revit crashed, whether you need to do anything about it, and get
your model back. CrashDetector reads Revit's journal files, turns each session
into a readable timeline, gives every crash a verdict (fixable or probably
random) and keeps restore points of your models so one button gets you back
to the last good state before the crash. A dashboard shows all of it.

CrashDetector can't stop Revit crashing. Crashes happen inside Autodesk's code.
What it does is explain crashes, warn you before risky conditions, and make
recovery fast.

> Status: built: the journal parser, crash verdicts, Crash Report, Open
> Safely, Speed Check, Startup Doctor, Reset Local Copy, Pre-flight Check, Live Warnings,
> Restore Points, Dashboard and Settings. Not built yet: save nudges.

## Install
In pyRevit, open Extensions and install CrashDetector, or run:

```
pyrevit extend ui CrashDetector https://github.com/AKI-BAS/CrashDetector.git
```

Reload pyRevit. A **CrashDetector** tab appears.

For development, keep a clone anywhere. In a folder listed under pyRevit
Settings > Custom Extension Directories, add a folder link named
`CrashDetector.extension` that points at the clone, for example:

```
mklink /J "S:\Pyrevit tools homemade\CrashDetector.extension" "D:\code\CrashDetector"
```

Then reload pyRevit.

## Safety: CrashDetector must never break Revit
- **It never changes a model.** No transactions, no save, sync, delete or
  purge calls anywhere in the code. A test (`tests/test_safety.py`) fails if
  one is ever added. Restoring and resetting only copy or move files, and
  never over an existing model. Open Safely only changes its own copy.
- **Hooks can't raise.** Each hook file is one `try` with a bare `except`,
  so even a missing module or a .NET error stays inside CrashDetector.
  Checked by a test.
- **Breaker.** Hooks run under a guard (`guard.py`). If one fails 3 times
  or takes longer than half a second 3 times on the same day, it pauses
  itself until the next day and says so once. Revit carries on.
- **Off switch.** Create an empty file called `OFF` in
  `%LOCALAPPDATA%\CrashDetector` (or set `"safe_mode": true` in
  `settings.json`) and every hook stops. The buttons still work.
- **Quick buttons.** Each button reads only recent journals (Pre-flight
  Check: the newest 20 from the last 30 days, Crash Report 15, Dashboard 60
  from 90 days; see `report.SCOPE`). Journals that ended cleanly with no sign
  of trouble are only skimmed for a few markers, not read line by line, and
  every result is cached, so the second run is near instant.
- **Fast hooks.** No journal reading in hooks. Memory is measured at most
  once a minute. Restore point copies run in their own low-priority process.
- **Windows.** Every click in a CrashDetector window is wrapped: an error
  is logged and shown, never passed up to Revit. If a window can't load, the
  button falls back to plain pyRevit lists.
- **No network**, and only IronPython 2.7 syntax, both checked by tests.
- Everything that goes wrong is written to `%LOCALAPPDATA%\CrashDetector\log.txt`.

## Buttons
- **Crash Report** (built): reads your last 25 journals and lists the
  sessions, newest first, with how each ended: clean, CRASH, unknown, or
  running (the session you're in). Crashes show their verdict in the list.
  It opens the CrashDetector window: sessions on the left; on the right the
  headline, a drawing of the model (a damaged link shows as a second,
  dissolving copy), what happened, what to do, action buttons (Reset local
  copy, open the journal, show its folder, copy the report) and the journal
  lines it's based on. If the window can't load it falls back to pyRevit's
  list and output window, and logs why. For a crash it
  also checks the Windows Event Log for a Revit crash within 2 minutes.
  It reads every installed Revit version (at least the newest 3 journals of
  each), so a version that won't start shows up from inside another one.
  Shift+Click: only the version that is running.
  Parsed journals are cached in `%LOCALAPPDATA%\CrashDetector\cache\`, so the
  second run is quick.
- **Pre-flight Check** (built): run it after opening a model, before you
  work. It checks free memory (and past low-memory crashes on this PC),
  elements and views in this model that were named in past crashes
  ("System exception ... for element N ... in dbview V", counted over all
  journals, with Select and Open view buttons), links whose local copy
  failed to load before (with Reset), add-ins running now that were involved
  in crashes, this model's crash history and its warning count. Judging is in
  `preflight.py` and `culprits.py` (pure, tested). It lowers the risk of a
  crash; it cannot rule one out. The window stays open while you work: "Open
  plan view N and select the item" opens the view and selects the element
  Revit was drawing when it failed (named with its category). Run again
  re-checks; clicking the ribbon button again brings the open window back.
- **Live Warnings** (built, on by default, the button turns them on or off):
  quiet Windows notifications while you work, from hooks in `hooks/`. They
  fire when you open a view that crashed Revit before (once a day per view),
  when free memory drops below 2 GB or 10% (at most every 10 minutes), when a
  workshared model has not been synced for 60 minutes (again every 30), and
  when you open a model with a damaged link copy or items that crashed Revit
  before. Hooks never read journals: Crash Report, Pre-flight Check and this
  button save a small index (`cache\watch.json`) that the hooks look up.
  Thresholds live in `%LOCALAPPDATA%\CrashDetector\settings.json`.
- **Open Safely** (built): opens a model that keeps crashing with as little
  loaded as possible. The list shows models from your recent journals, the
  ones that crashed or would not open first ("Browse for a file..." for any
  other). A file is first copied to `Documents\CrashDetector Safe Copies\
  <Model>_SAFE_<yyyymmdd-HHMM>.rvt` and only the copy is touched: its Revit
  links are switched off (`TransmissionData`, on the copy only), and it opens
  detached with all worksets closed. A cloud model opens straight from the
  cloud, detached, worksets closed (links on their own worksets stay
  unloaded). Audit is ticked when the model's data looked damaged before.
  Then open worksets one at a time in Manage Worksets to find the one that
  crashes. The last 3 safe copies are kept. Crash Report has an "Open X
  safely" button for the crashed model. Choosing and wording are in
  `safeopen.py` (pure, tested), the Revit side in `safeflow.py`. Revit Server
  models are not supported yet. Your model is never changed: a test checks
  that links are only switched off in the copy.
- **Speed Check** (built): what makes Revit slow on this PC, from the
  timings Revit writes into its own journals (newest 40 from the last 60
  days, cached in `cache\speed.json`). It shows Revit start-up and the
  add-ins that were starting during the longest wait (Revit logs "Starting
  External Application" after an add-in's start-up ran, so a long stretch
  without a time stamp points at the add-ins inside it; the journal can't
  split it between them), how long each model takes to open (with links and
  the first view), sync (time in the Synchronize dialog is left out; a sync
  cancelled in its dialog is dropped) and save (Save As dialog left out), the
  slowest views to open the first time, and the warning count of the open
  model. Each slow item says what to try. Add-ins that are not Autodesk's or
  pyRevit's can be switched off: their `.addin` file (or `.bundle` folder) is
  MOVED to `%LOCALAPPDATA%\CrashDetector\disabled-addins` and listed with a
  "Switch back on" button; it takes effect next time Revit starts. Add-ins
  installed for all users need administrator rights. Cloud model copies in
  the Collaboration Cache not used for 60 days can be moved aside into the
  same backup Reset Local Copy uses, and "Empty old backups" deletes
  CrashDetector backups older than 14 days (the only delete, after a
  confirm, and only folders with CrashDetector's manifest). Reading and
  judging: `speed.py`; add-ins: `addins.py`; caches: `tidy.py` (all pure,
  tested).
- **Startup Doctor** (built): for a Revit version that won't start. When a
  journal stops before Revit finished starting (no model, no command, no
  `doStartupWarnings`), the verdict is "Revit failed to start": it says
  whether any add-in had started yet, names the versions that started fine
  after it, and offers "Run Startup Doctor". The doctor is a plain window
  with buttons, no typing: `tools\StartupDoctor.vbs` (double-click it, use
  the ribbon button, or the desktop shortcut the window offers to make). It
  runs outside Revit, so it also works when no Revit starts at all. You pick
  the version that won't start; it says how that version's last start
  ended, what the Windows Event Log blames and whether you are on Remote
  Desktop. Then it tries, one at a time: fresh settings (Revit.ini and UI
  layout), graphics card off, a fresh web cache, the version's add-ins off,
  and shared add-ins (ApplicationPlugins) off. Before each try it renames or
  copies what it changes and writes it to
  `%LOCALAPPDATA%\CrashDetector\startup-doctor\undo.json`, starts Revit for
  you and watches the journal: a crash or close before the Home screen puts
  the step back and moves on; "It opened" offers to keep it (add-in steps
  are put back so you can find the add-in). If nothing helps it puts
  everything back and walks you to Repair. Nothing is deleted, and it never
  touches models, journals or the Collaboration Cache. Changes left by a
  window closed mid-way are offered back the next time it opens
  (`StartupDoctor.ps1 -Undo` does it from a command line). Not run on
  Windows yet.
- **Reset Local Copy** (built): for a cloud model (ACC / BIM 360) that
  says "Data in file X.rvt is corrupt and needs to be manually recovered"
  only on your computer while colleagues open it fine. That usually means
  your local copy in the Collaboration Cache is damaged, not the model.
  Pick the model (names come from your journals; models that failed to
  load are listed first, links marked "(link)") and CrashDetector MOVES its cache files (local
  copy, `_backup` folder, `CentralCache` and `LinkedModels` copies,
  `PacCache` folder) into `%LOCALAPPDATA%\CrashDetector\cache-backup\`.
  Nothing is deleted. Then open the model again from Autodesk Docs and
  Revit downloads a fresh copy. Changes you had not synced stay in the
  backup folder but are not in the model you open. It refuses while the
  model is open, and if any file is in use it puts everything back.
  Shift+Click: undo a reset (it never overwrites a fresh copy Revit
  already downloaded).
- **Failed opens** show in Crash Report as `OPEN FAILED`, even though Revit
  itself kept running. Confirmed on a real case (journal.0277): the model
  asked for was fine, but a linked model rebuilt from the local caches hit
  `ArchiveException 105 corruptData`. The verdict names that link and says
  to reset its local copy.
- **Restore Points** (built): every restore point, the open model first,
  then Revit's own backups of that model (`Model.0001.rvt`), then other
  models. Each shows when it was taken, after a save or a sync, and its size.
  The newest copy before each crash is marked "Last copy before the crash".
  "Restore as a new file" copies it to `<Model>_RESTORED_<yyyymmdd-HHMM>.rvt`
  next to the original (cloud models: `Documents\CrashDetector Restored`).
  The original is never overwritten. "Open restored copy" opens it detached,
  worksets kept, so it can never write to the central model.
- **Dashboard** (built): writes `%LOCALAPPDATA%\CrashDetector\dashboard.html`
  and opens it in your browser. Shift+Click: all Revit versions.
- **Settings** (built): restore point limits (copies per model, total space,
  share of free disk, age, minutes between copies), live warning thresholds,
  and "Pause all background features". Values are checked against sensible
  limits before saving. If the window can't load, settings.json opens in
  Notepad.

## Crash verdicts
Every crash gets one category, a confidence (high, medium, low) and the
journal lines that led to it.

| Category | Signs in the logs | What to do |
|---|---|---|
| Add-in | Last commands or errors point at an external add-in; Windows Event Log names an add-in DLL as the faulting module; same add-in present across repeat crashes | Update or disable that add-in |
| Graphics | DirectX / graphics errors, crash in a view or on view change, old GPU driver | Update the driver; try the other graphics mode in Options |
| Memory | RAM close to full in the last memory readings before the crash | Close other models, unload links, more RAM |
| Corruption | `Missing ESSchema`, corruption / unrecoverable error messages, crash on open | Audit the model; restore a point from before it started |
| Sync / network | Crash during save, sync or reload latest; central path on the network | Check the server; sync more often; check the central model |
| Model health | Same model crashes for several sessions or users | Health check: warnings, groups, links, in-place families |
| Random | No repeating pattern, no strong signal | Note it; act only if it comes back |

Rules live in `lib/crashdetector/rules.json` so new patterns can be added
without code changes. How it works:
- **Rules** are regexes over the parsed events, the last journal lines or
  the Event Log text. Each has a category, a weight, a cause and a fix. A
  rule adds its weight once, however many lines match.
- **Checks** need more than a regex. Their weights, thresholds and wording
  are in the same file:
  - Memory: under 10% RAM free near the crash (weight 5), or under 20% (2).
  - An add-in that was still starting when the journal stopped (2).
  - The Event Log names an add-in's DLL (5) or a graphics driver (5).
  - A save, sync or open that started but never finished (3).
  - The same model crashed 2 more times in 30 days (3), or the same add-in
    was loading in another crash (2).
- The category with the highest total wins. 5 or more is high confidence,
  3 to 4 medium, 2 low. A crash below 2 is "random". A session that just
  stops (no crash line) with no signal is "unknown".
- Weaker signals from other categories are listed under the verdict.

What it says about your real crashes (the test fixtures):

| Journal | Verdict | Based on |
|---|---|---|
| 0264, Revit 2025.5 | Graphics, medium | `System exception in generateViewSpecificGRep ... RvtLinkInstance`, then `captureTryCrash` |
| 0007, Revit 2026.5 | Sync / network, low | Worksets turned on 3 seconds before `captureTryCrash` |
| 0009, Revit 2026.5 | Add-in (pyRevit), low | PyRevitLoader started but never finished, then the journal stops |
| 0022 and 0067, Revit 2025.2 | Memory, high | Under 3% of 14 GB RAM free; network drops as a weaker signal |

## Restore points
Revit only keeps backups when you save, and only a few. CrashDetector adds its
own (built, `snapshots.py` is pure and tested, `snaphook.py` runs in Revit):

- After every **save** and **sync with central** (hooks `doc-saved.py`,
  `doc-synced.py`), the model file on disk is copied to
  `%LOCALAPPDATA%\CrashDetector\snapshots\<Model>_<id>\` as
  `<Model>_<yyyymmdd-HHMMSS>_<journal.NNNN>_<save|sync>.rvt`.
  For a cloud model the file copied is your local copy in the Collaboration
  Cache.
- The copy runs in its own hidden Windows process (`copy` to `.partial`, then
  rename), so Revit never waits for it. A copy that never finished is cleaned
  up after a day.
- Kept: last 3 per model, max 5 GB in total and never more than 10% of the
  free disk space. Copies older than 7 days go, but the newest copy of each
  model always stays. Oldest go first. Cleanup only
  ever deletes snapshot files inside the snapshot folder.
- At least 15 minutes between restore points of the same model, so big
  models don't get copied on every save.
- Skipped (and logged) when the disk has less than twice the model size plus
  1 GB free.
- Settings in `%LOCALAPPDATA%\CrashDetector\settings.json`, section
  `restore_points`: `enabled`, `keep_per_model`, `max_total_gb`,
  `max_disk_pct`, `max_age_days`,
  `min_minutes`, `folder`. This switch is separate from Live Warnings.

**Save nudges** (optional): a small warning when the risk is high, e.g. RAM
above 85%, more than 45 minutes since the last save, or a model that has
crashed before.

## Dashboard
One local page, made fresh each time you click the button. Fonts and
pictures are inside the file, nothing loads from the internet and no server
is needed. It shows (`dashboard.py`, pure and tested):
- Sessions, crashes, models that would not open, the share that ended
  without trouble, and restore points with the space they use.
- Sessions per day for the last 30 days, failures in blue (hover a bar for
  numbers, or show it as a table).
- What went wrong: crashes and failed opens by cause.
- Models, most trouble first, with their newest restore point.
- Recent trouble: headline, the fix, and the journal line it is based on.
- Elements, views, links and add-ins named in failures.
- Light and dark, following Windows.

## What's in a journal
Journals are in
`%LOCALAPPDATA%\Autodesk\Revit\Autodesk Revit 20xx\Journals\`.
CrashDetector reads:
- `journal.NNNN.txt`: the session log (commands, dialogs, errors, memory
  readings, add-ins loaded, files opened).
- Worker journals (`journal.NNNN.worker*.txt`): saves, loads, add-ins.
- Whether crash dump files (`.dmp`, `Dump*.txt`) exist for that session.
- Windows Event Log, Application, event 1000 for Revit.exe: the faulting
  module.

Journals hold usernames, file paths and server names. Everything stays on
the machine.

## Later
- **Journal replay (experimental)**: cut the crash journal off just before
  the command that crashed and replay it on top of the restore point to get
  back unsaved work. Needs the same Revit build, add-ins and links. Opt-in.
- **Company tier**: each machine sends its sessions to a central backend;
  one dashboard for the whole office (crashes by add-in, model, machine,
  Revit build). Usernames and paths can be anonymised.
- Cloud models (ACC / BIM 360): not covered yet.

## Not tested in Revit yet
Everything so far was only run in CPython 3.13, against real journals and a
stand-in for pyRevit. Check on the first run inside pyRevit (IronPython 2.7):
- The `crashdetector` modules import and run under IronPython 2.7. They are
  written for 2.7 (no f-strings, `io.open`), but nobody has run them there yet.
- The WPF windows in `lib/crashdetector/ui/` (Crash Report and Reset Local
  Copy). Their wording comes from `view.py`, which is tested; the layout
  code has never run. If a window fails, the button falls back to the plain
  pyRevit list and logs the error to `%LOCALAPPDATA%\CrashDetector\log.txt`.
- Bundled fonts in `ui/fonts/` (Inter, Inter Tight, Geist Mono, SIL Open
  Font License, renamed "CD ..." so they never clash with installed fonts).
- Event Log lookup (`eventlog.read_events`). It uses .NET's
  `EventLogReader` and has never run against a real Event Log. If it fails
  it returns nothing and the verdict comes from the journal alone.
- How long the first run takes on big journals (a 90 MB journal takes 4 s
  in CPython; IronPython is likely slower). After that the cache is used.
- Reading the journal of the session that is running now. Revit keeps that
  file open, and IronPython may not be allowed to read it.
- Reading UTF-16 journals. That's only tested with journals converted to
  UTF-16, not with one Revit wrote.
- Worker journals (`journal.NNNN.worker1.log`) aren't read yet.
- **Restore points**: the background copy (`cmd.exe` started with
  `System.Diagnostics.Process`) while Revit has the model open, and opening a
  restored copy detached with `OpenAndActivateDocument`.
- **Open Safely**: copying with a progress bar, `TransmissionData` on the
  copy, `OpenAndActivateDocument` with closed worksets and detach, and the
  cloud path from `ConvertCloudGUIDsToCloudPath` (it tries the journal's
  region first, then the others).
- **Startup Doctor**: the PowerShell script has never run (there was no
  PowerShell to test it with). Run it once on a working version and answer
  "skip" to each step to see the diagnosis part first.
- **Speed Check**: the timing lines are confirmed on Revit 2025 journals
  only. Switching add-ins off (moving files under `%APPDATA%` and
  `%PROGRAMDATA%`) and `doc.GetWarnings()` on a big model.
- **Reset Local Copy**: the cache layout comes from real journals and one
  screenshot (Revit 2025). Checking which cloud models are open uses
  `doc.GetCloudModelPath().GetModelGUID()`.

## Known limits
- A restore point is the last saved state. Work after it is lost unless
  journal replay works.
- Verdicts are pattern matching on logs, not proof. The evidence lines are
  always shown so you can judge them.
- Killed sessions (Task Manager, power cut) look like crashes with no error;
  they get the category "unknown".

## Journal parser (built)
`crashdetector.journal.parse_journal(path)` returns a Session (see `docs/data-shapes.md`)
with:
- Revit version and build, user, machine (only shown for cloud models),
  start and end time.
- How it ended: `clean`, `crash` or `unknown`, plus the lines that show it
  (`exit_evidence`). `crash` means a crash line (see the table) or a crash
  dump `journal.NNNN.0001.dmp` next to the journal. Abbreviated journals
  from crash reports are marked `abbreviated: true`. In those, line numbers
  after the cut don't match the original file.
  `unknown` means the journal just stops: Revit was killed, it is still
  running, or it crashed without leaving a trace. The parser never says
  `killed` because the journal alone can't show that. Phase 2 (Event Log)
  decides.
- Models opened, created or saved under a new name. Linked models are
  included and marked with `link: true`. Cloud and server models are marked
  as workshared.
- Add-ins. `started: false` marks one that began loading but never finished.
  That's useful when Revit dies during startup.
- Events with times and line numbers: commands, saves and syncs (start and
  done), opens, dialogs and errors.
- Memory readings (free RAM and Revit's own use) and the last 60 lines that
  aren't noise.

Journal lines confirmed on real Revit 2025.5 and 2026.5 journals:

| What | Line in the journal |
|---|---|
| Time | `'C 07-Dec-2026 13:15:03.451;` (also `'E`, `'H`, often indented) |
| Sync | `Jrn.Command ... ID_FILE_SAVE_TO_CENTRAL`, done: `[Jrn.Content.SyncWithCentral]` |
| Save | `ID_REVIT_FILE_SAVE`, done: `[Jrn.Content.Save]` |
| Save As | `ID_REVIT_FILE_SAVE_AS`, done: `[Jrn.Content.SaveAs]` |
| Clean exit | `<-desktop ExitNativeInstance`, then `finished recording journal file` |
| Fatal error | `ExceptionCode=0xc0000005 ...`, `SLOG ... >Crash`, `TaskDialog_Fatal_Error_Occured`, then `program terminated` |
| Open / link / new | `[Jrn.Content.Open]`, `[Jrn.Content.InternalOpen]`, `[Jrn.Content.Created]` |
| Crash, caught | `captureTryCrash 0xc0000005`, often after `System exception in ...` |
| Add-ins | `API_SUCCESS { Starting External Application: ...}` |
| Memory | `RAM Statistics:` and `Delta VM: ...; RAM: Avail ... MB, Used ... MB` |

Seen so far: 10 clean and 5 crashed sessions, on Revit 2025.2, 2025.5 and
2026.5. No UTF-16 journal yet. `Dump file:` lines come from a web example
and haven't been seen in a real journal.

## Development
Test fixtures are real journals, anonymised first:

```
python tools/anonymise_journal.py IN OUT --word ACME --term ACMEprint=Printer --check <name>
```

It replaces user, machine and server names, Autodesk user ids, project
folders, cloud project and model ids, model names and text typed into
dialogs. `--check` makes it fail if a name is still there. Read the output
before you commit it anyway.

Run the tests from the repo root: `python -m pytest tests`.

Pure-Python modules (`journal`, `classify`, `snapshots`, `dashboard`) run in
CPython for testing, against real journals in `tests/fixtures/journals/`.
Revit-only code (`restore`, hooks, buttons) is kept thin.
