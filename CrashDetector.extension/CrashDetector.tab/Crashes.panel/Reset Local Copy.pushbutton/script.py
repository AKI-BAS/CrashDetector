# -*- coding: utf-8 -*-
"""Reset Local Copy: move one cloud model's Collaboration Cache to a backup
folder so Revit downloads a fresh copy. Shift+Click: undo a reset.

Shows the CrashDetector window (crashdetector.ui). If that window cannot
load, it falls back to the plain pyRevit lists and alerts.
"""
import os
import traceback

from pyrevit import forms

from crashdetector import cloudcache, report, resetflow
from crashdetector.log import app_dir, log

app = __revit__.Application                      # noqa: F821 (pyRevit global)
shift = __shiftclick__                           # noqa: F821 (pyRevit global)

LOCALAPPDATA = os.environ.get("LOCALAPPDATA", "")
BACKUP_ROOT = os.path.join(app_dir(), "cache-backup")


def open_cloud_guids():
    """Model guids of cloud models open in this Revit right now."""
    guids = set()
    for doc in app.Documents:
        try:
            if doc.IsModelInCloud:
                guids.add(str(doc.GetCloudModelPath().GetModelGUID()).lower())
        except Exception:   # noqa: BLE001 - older API or odd document
            pass
    return guids


def make_flow(version):
    paths = []
    for _, folder in report.journal_dirs(LOCALAPPDATA, [version]):
        paths.extend(report.list_journals(folder))
    with forms.ProgressBar(title="Reading journals ({value} of {max_value})") as pb:
        sessions = report.load_sessions(
            paths, cache_path=os.path.join(app_dir(), "cache", "sessions.json"),
            current=app.RecordingJournalFilename,
            on_progress=lambda i, n: pb.update_progress(i + 1, n))
    return resetflow.Flow(sessions, LOCALAPPDATA, version, BACKUP_ROOT, open_cloud_guids, log)


# ------------------------------------------------------------- plain fallback

def plain_reset(flow):
    rows = flow.choices()
    if not rows:
        forms.alert("No cloud models found in your Revit %s cache." % flow.version)
        return
    labels = ["%s%s  |  %s" % (("DAMAGED  |  " if c.card["damaged"] else ""), c.card["title"],
                               c.card["sub"]) for c in rows]
    picked = forms.SelectFromList.show(
        labels, title="Reset Local Copy: pick the model that won't open",
        button_name="Next", multiselect=False, width=900)
    if not picked:
        return
    choice = rows[labels.index(picked)]
    if flow.is_open(choice):
        forms.alert("%s is open in Revit right now. Close it first (sync if you can), "
                    "then run Reset Local Copy again." % choice.model["name"])
        return
    folder, moves, listing = flow.plan(choice)
    ok = forms.alert(
        "Move your local copy of %s out of the Revit cache?" % choice.model["name"],
        sub_msg=("These will be MOVED (not deleted) to:\n%s\n\n%s\n\n"
                 "Next time you open the model from ACC, Revit downloads a fresh copy.\n"
                 "Changes you had not synced stay in the backup folder but will NOT be "
                 "in the model you open. Shift+Click the button to undo." % (folder, "\n".join(listing))),
        yes=True, no=True)
    if not ok:
        return
    try:
        flow.run(choice, folder, moves)
    except Exception as err:   # noqa: BLE001
        log("Reset Local Copy: move failed, rolled back:\n" + traceback.format_exc())
        forms.alert("Nothing was changed: a file is in use (%s).\n\nClose the model in every "
                    "Revit window, or restart Revit, and try again." % err)
        return
    forms.alert("Done. Your local copy of %s is in:\n%s\n\nNow open the model again from "
                "Autodesk Docs (Open > Autodesk Docs). Revit downloads a fresh copy, which "
                "can take a few minutes." % (choice.model["name"], folder))


def plain_undo(flow):
    cards = flow.backups()
    if not cards:
        forms.alert("No resets to undo.")
        return
    labels = ["%s  |  %s" % (c["sub"], c["title"]) for c in cards]
    picked = forms.SelectFromList.show(labels, title="Undo a Reset Local Copy",
                                       button_name="Undo", multiselect=False)
    if not picked:
        return
    card = cards[labels.index(picked)]
    if not forms.alert("Put the old local copy of %s back?" % card["title"], yes=True, no=True):
        return
    try:
        flow.undo(card)
    except Exception as err:   # noqa: BLE001
        log("Reset Local Copy undo failed:\n" + traceback.format_exc())
        forms.alert("Undo did not run: %s" % err)
        return
    forms.alert("The old local copy is back in the Revit cache.")


def main():
    flow = make_flow(str(app.VersionNumber))
    try:
        from crashdetector import ui
        win = ui.ResetWindow(flow, undo_mode=bool(shift))
    except Exception:   # noqa: BLE001 - never leave the user with nothing
        log("Reset Local Copy window failed, using plain lists:\n" + traceback.format_exc())
        (plain_undo if shift else plain_reset)(flow)
        return
    win.show_dialog()


try:
    main()
except:   # noqa: E722 - .NET errors too; never let the button take Revit down; show and log it
    log("Reset Local Copy failed:\n" + traceback.format_exc())
    forms.alert("Reset Local Copy hit an error. Details are in %LOCALAPPDATA%\\CrashDetector\\log.txt.")
