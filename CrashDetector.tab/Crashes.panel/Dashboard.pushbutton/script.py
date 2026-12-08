# -*- coding: utf-8 -*-
"""Dashboard: write %LOCALAPPDATA%\\CrashDetector\\dashboard.html and open it.
Numbers and layout live in crashdetector.dashboard (pure, tested).
Shift+Click: all installed Revit versions.
"""
import io
import os
import time
import traceback

from pyrevit import forms

from crashdetector import cloudcache, dashboard, report, snapshots, watch
from crashdetector.log import app_dir, log

LIMIT = 200          # journals per Revit version (the cache keeps re-runs quick)

app = __revit__.Application                      # noqa: F821 (pyRevit global)
shift = __shiftclick__                           # noqa: F821 (pyRevit global)
LOCALAPPDATA = os.environ.get("LOCALAPPDATA", "")
UI_DIR = os.path.join(os.path.dirname(dashboard.__file__), "ui")


def main():
    dirs = report.journal_dirs(LOCALAPPDATA, None if shift else [str(app.VersionNumber)])
    paths = []
    for _, folder in dirs:
        paths.extend(report.list_journals(folder, LIMIT))
    with forms.ProgressBar(title="Reading journals ({value} of {max_value})") as pb:
        sessions = report.load_sessions(
            paths, cache_path=os.path.join(app_dir(), "cache", "sessions.json"),
            current=app.RecordingJournalFilename,
            on_progress=lambda i, n: pb.update_progress(i + 1, n))
    rows = report.build_rows(sessions)
    watch.save_index(app_dir(), rows, cloudcache.known_cloud_models(sessions))
    snaps = snapshots.list_snapshots(snapshots.load_settings(app_dir())["folder"])
    data = dashboard.summarize(rows, snaps, time.strftime("%Y-%m-%dT%H:%M:%S"))
    html = dashboard.render(data, dashboard.load_assets(UI_DIR))
    out = os.path.join(app_dir(), "dashboard.html")
    if not os.path.isdir(app_dir()):
        os.makedirs(app_dir())
    with io.open(out, "w", encoding="utf-8") as f:
        f.write(html)
    os.startfile(out)


try:
    main()
except:   # noqa: E722 - .NET errors too; never let the button take Revit down; show and log it
    log("Dashboard failed:\n" + traceback.format_exc())
    forms.alert("Dashboard hit an error. Details are in %LOCALAPPDATA%\\CrashDetector\\log.txt.")
