# -*- coding: utf-8 -*-
"""Open Safely: open a model that keeps crashing with as little loaded as
possible. Files are copied first; only the copy is opened. Never changes a model.
Choosing and wording: crashdetector.safeopen (pure, tested). Revit side: safeflow.
"""
import os
import traceback

from pyrevit import forms

from crashdetector import report, safeflow
from crashdetector.log import app_dir, log

uiapp = __revit__                                # noqa: F821 (pyRevit global)
app = uiapp.Application
LOCALAPPDATA = os.environ.get("LOCALAPPDATA", "")


def rows():
    try:
        paths = report.recent_journals(LOCALAPPDATA, [str(app.VersionNumber)], "report")
        with forms.ProgressBar(title="Reading journals ({value} of {max_value})") as pb:
            sessions = report.load_sessions(
                paths, cache_path=os.path.join(app_dir(), "cache", "sessions.json"),
                current=app.RecordingJournalFilename, quick=True,
                on_progress=lambda i, n: pb.update_progress(i + 1, n))
        return report.build_rows(sessions)
    except Exception:   # noqa: BLE001 - Browse still works without the list
        log("Open Safely: could not read journals:\n" + traceback.format_exc())
        return []


try:
    safeflow.run(uiapp, rows())
except:   # noqa: E722 - .NET errors too; never let the button take Revit down; show and log it
    log("Open Safely failed:\n" + traceback.format_exc())
    forms.alert("Open Safely hit an error. Your model was not changed. "
                "Details are in %LOCALAPPDATA%\\CrashDetector\\log.txt.")
