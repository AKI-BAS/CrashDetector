# -*- coding: utf-8 -*-
"""Crash Report: recent sessions, how they ended, and a verdict per crash.

Thin Revit/pyRevit wrapper around crashdetector.report (pure, tested in CPython).
Shift+Click: all installed Revit versions.
"""
import os
import traceback

from pyrevit import forms, script

from crashdetector import classify, eventlog, report
from crashdetector.log import app_dir, log

LIMIT = 25

app = __revit__.Application                      # noqa: F821 (pyRevit global)
shift = __shiftclick__                           # noqa: F821 (pyRevit global)


def main():
    version = str(app.VersionNumber)
    localappdata = os.environ.get("LOCALAPPDATA", "")
    dirs = report.journal_dirs(localappdata, None if shift else [version])
    if not dirs:
        forms.alert("No Revit journal folder found under %LOCALAPPDATA%\\Autodesk\\Revit.")
        return
    paths = []
    for _, folder in dirs:
        paths.extend(report.list_journals(folder, LIMIT))
    current = app.RecordingJournalFilename

    with forms.ProgressBar(title="Reading journals ({value} of {max_value})") as pb:
        sessions = report.load_sessions(
            paths, cache_path=os.path.join(app_dir(), "cache", "sessions.json"),
            current=current, on_progress=lambda i, n: pb.update_progress(i + 1, n))
    rows = report.build_rows(sessions)
    by_label = dict((r["label"], r) for r in rows)
    picked = forms.SelectFromList.show(
        [r["label"] for r in rows], title="Crash Report: recent sessions",
        button_name="Show", multiselect=True, width=900)
    if not picked:
        return

    out = script.get_output()
    out.set_title("Crash Report")
    for label in picked:
        row = by_label[label]
        s, verdict = row["session"], row["verdict"]
        if verdict is not None:
            # Add the Windows Event Log (faulting module) for the chosen crash.
            events = eventlog.read_events(verdict["crash_time"]) if verdict.get("crash_time") else []
            verdict = classify.classify(s, eventlog=events, history=sessions)
        out.print_md(report.format_report(s, verdict))
        out.print_md("---")


try:
    main()
except Exception:   # never let the button take Revit down; show and log it
    log("Crash Report failed:\n" + traceback.format_exc())
    forms.alert("Crash Report hit an error. Details are in %LOCALAPPDATA%\\CrashDetector\\log.txt.")
