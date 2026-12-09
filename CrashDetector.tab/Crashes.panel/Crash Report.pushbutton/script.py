# -*- coding: utf-8 -*-
"""Crash Report: recent sessions, how they ended, and a verdict per crash.

Shows the CrashDetector window (crashdetector.ui). If that window cannot
load, it falls back to the plain pyRevit list and output window.
Every installed Revit version, so a version that won't start shows up
here too. Shift+Click: this Revit version only.
"""
import os
import subprocess
import traceback

from pyrevit import forms, script

from crashdetector import classify, cloudcache, eventlog, report, resetflow, view, watch
from crashdetector.log import app_dir, log

app = __revit__.Application                      # noqa: F821 (pyRevit global)
shift = __shiftclick__                           # noqa: F821 (pyRevit global)
LOCALAPPDATA = os.environ.get("LOCALAPPDATA", "")
PENDING = []   # a session whose model the user wants to open safely


def open_cloud_guids():
    guids = set()
    for doc in app.Documents:
        try:
            if doc.IsModelInCloud:
                guids.add(str(doc.GetCloudModelPath().GetModelGUID()).lower())
        except Exception:   # noqa: BLE001 - older API or odd document
            pass
    return guids


def load():
    version = str(app.VersionNumber)
    if not report.journal_dirs(LOCALAPPDATA, [version] if shift else None):
        return None, None
    paths = report.recent_journals(LOCALAPPDATA, [version] if shift else None, "report")
    with forms.ProgressBar(title="Reading journals ({value} of {max_value})") as pb:
        sessions = report.load_sessions(
            paths, cache_path=os.path.join(app_dir(), "cache", "sessions.json"),
            current=app.RecordingJournalFilename, quick=True,
            on_progress=lambda i, n: pb.update_progress(i + 1, n))
    rows = report.build_rows(sessions)
    watch.save_index(app_dir(), rows, cloudcache.known_cloud_models(sessions))
    return sessions, rows


def enrich(sessions):
    """Add the Windows Event Log (faulting module) once a crash is picked."""
    def run(row):
        s, verdict = row["session"], row["verdict"]
        if verdict is None or not verdict.get("crash_time"):
            return row
        events = eventlog.read_events(verdict["crash_time"])
        return dict(row, verdict=classify.classify(s, eventlog=events, history=sessions))
    return run


def on_action(sessions):
    def run(act, row, window):
        path = row["session"].get("journal_path") or ""
        if act["id"] == "journal" and os.path.exists(path):
            os.startfile(path)
        elif act["id"] == "folder" and path:
            subprocess.Popen(["explorer", "/select,", path])
        elif act["id"] == "reset":
            from crashdetector import ui
            flow = resetflow.Flow(sessions, LOCALAPPDATA, str(app.VersionNumber),
                                  os.path.join(app_dir(), "cache-backup"), open_cloud_guids, log)
            ui.ResetWindow(flow, preselect_guid=act.get("target_guid")).show_dialog()
        elif act["id"] == "startup_doctor":
            from crashdetector import doctor
            doctor.launch(row["session"].get("revit_version"))
        elif act["id"] == "open_safely":
            # Opening a model from inside this window is not safe: close it first,
            # the Open Safely window comes up right after.
            PENDING[:] = [row["session"]]
            window.Close()
    return run


def show_window(sessions, rows):
    from crashdetector import ui
    foot = ("Revit %s only." % app.VersionNumber if shift else
            "All installed Revit versions. Shift+Click the button for Revit %s only." % app.VersionNumber)
    ui.ReportWindow(rows, enrich=enrich(sessions), on_action=on_action(sessions),
                    foot=foot).show_dialog()


def show_plain(sessions, rows):
    """Fallback: the pyRevit list and output window."""
    by_label = dict((r["label"], r) for r in rows)
    picked = forms.SelectFromList.show(
        [r["label"] for r in rows], title="Crash Report: recent sessions",
        button_name="Show", multiselect=True, width=900)
    if not picked:
        return
    out = script.get_output()
    out.set_title("Crash Report")
    for label in picked:
        row = enrich(sessions)(by_label[label])
        out.print_md(report.format_report(row["session"], row["verdict"]))
        out.print_md("---")


def main():
    sessions, rows = load()
    if sessions is None:
        forms.alert("No Revit journal folder found under %LOCALAPPDATA%\\Autodesk\\Revit.")
        return
    try:
        show_window(sessions, rows)
    except Exception:   # noqa: BLE001 - never leave the user with nothing
        log("Crash Report window failed, using the plain list:\n" + traceback.format_exc())
        show_plain(sessions, rows)
    if PENDING:
        from crashdetector import safeflow
        safeflow.run(__revit__, rows, preselect=PENDING[0])   # noqa: F821 (pyRevit global)


try:
    main()
except:   # noqa: E722 - .NET errors too; never let the button take Revit down; show and log it
    log("Crash Report failed:\n" + traceback.format_exc())
    forms.alert("Crash Report hit an error. Details are in %LOCALAPPDATA%\\CrashDetector\\log.txt.")
