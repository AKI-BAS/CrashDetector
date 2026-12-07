# CrashDetector (pyRevit extension)

Find out why Revit crashed, whether you need to do anything about it, and get
your model back. CrashDetector reads Revit's journal files, turns each session
into a readable timeline, gives every crash a verdict (fixable or probably
random) and keeps restore points of your models so one button gets you back
to the last good state before the crash. A dashboard shows all of it.

CrashDetector can't stop Revit crashing. Crashes happen inside Autodesk's code.
What it does is explain crashes, warn you before risky conditions, and make
recovery fast.

> Status: Phase 2 of 5. Built: the journal parser, crash verdicts and the
> **Crash Report** and **Reset Local Copy** buttons. Not built yet: Restore, Restore Points,
> Dashboard, Settings and save nudges (they are described below as planned).

## Install
Put the folder in pyRevit's extensions folder, named with the `.extension`
suffix:

```
%APPDATA%\pyRevit\Extensions\CrashDetector.extension\
```
(or clone it there from Git). Reload pyRevit. A **CrashDetector** tab appears.

## Buttons
- **Crash Report** (built): reads your last 25 journals and lists the
  sessions, newest first, with how each ended: clean, CRASH, unknown, or
  running (the session you're in). Crashes show their verdict in the list.
  Pick one or more to see the verdict, the likely cause, what to do and the
  journal lines it's based on, in pyRevit's output window. For a crash it
  also checks the Windows Event Log for a Revit crash within 2 minutes.
  Shift+Click: all Revit versions installed, not just the one running.
  Parsed journals are cached in `%LOCALAPPDATA%\CrashDetector\cache\`, so the
  second run is quick.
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
- **Restore**: pick a crash (or a model). CrashDetector finds the newest
  restore point from before the crash and copies it next to the original as
  `<Model>_RESTORED_<yyyymmdd-HHMM>.rvt`. The original is never overwritten.
  Workshared models open detached, worksets kept, so you decide how to put
  them back.
- **Restore Points**: every snapshot of the open model (or all models), with
  time, size and the session it came from. Open, restore or delete.
- **Pre-flight check** (planned, after Restore points): looks at the open
  model and your machine right now and lists what raises the crash risk:
  free RAM, links loaded, warning count, time since the last save, how often
  this model has crashed, add-ins seen in past crashes. It flags risk; it
  can't promise Revit won't crash.
- **Dashboard**: opens the dashboard in your browser.
- **Settings**: snapshot folder, how many to keep, max disk space, minimum
  time between snapshots, save nudges on/off.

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
own:

- After every **save** and **sync with central**, the file on disk is copied
  to the snapshot folder with a timestamp and the session id.
- Default folder: `%LOCALAPPDATA%\CrashDetector\snapshots\<model>\`.
- Kept: last 10 per model, max 20 GB in total (settings). Oldest go first.
- At least 15 minutes between snapshots of the same model (setting), so
  big models don't get copied on every save.
- Copies run in the background so Revit doesn't stall.
- Revit's own backups (`Model.0001.rvt`, `<Model>_backup\`) are listed too,
  so they can be restored the same way.

**Save nudges** (optional): a small warning when the risk is high, e.g. RAM
above 85%, more than 45 minutes since the last save, or a model that has
crashed before.

## Dashboard
A local page (`%LOCALAPPDATA%\CrashDetector\dashboard\index.html`), no server
needed. It shows:
- Timeline per model: sessions, saves, syncs, crashes, restore points.
- Crash list with verdicts, filters by model, category, Revit version and
  add-in.
- Totals: crashes per week, most common causes, add-ins involved most often.
- Each crash: summary, evidence lines, the fix, and the restore point that
  would be used.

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
- **Crash Report** button: the list window (`forms.SelectFromList`), the
  progress bar and the output window. The test uses fakes for these.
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

Run the tests from `CrashDetector.extension`: `python -m pytest tests`.

Pure-Python modules (`journal`, `classify`, `snapshots`, `dashboard`) run in
CPython for testing, against real journals in `tests/fixtures/journals/`.
Revit-only code (`restore`, hooks, buttons) is kept thin.
