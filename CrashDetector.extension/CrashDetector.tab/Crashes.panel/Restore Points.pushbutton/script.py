# -*- coding: utf-8 -*-
"""Restore Points: list the copies taken after save and sync, and restore one
as a NEW file (<Model>_RESTORED_<yyyymmdd-HHMM>.rvt). Never overwrites a model.
Choosing and naming live in crashdetector.snapshots (pure, tested).
"""
import os
import time
import traceback

from pyrevit import forms

from crashdetector import report, snaphook, snapshots, view
from crashdetector.log import app_dir, log

LIMIT = 60

uiapp = __revit__                                # noqa: F821 (pyRevit global)
app = uiapp.Application
LOCALAPPDATA = os.environ.get("LOCALAPPDATA", "")


def documents():
    from System import Environment
    return Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments)


def crash_rows():
    """Recent sessions from the journal cache, to mark 'last copy before the crash'."""
    try:
        paths = []
        for _, folder in report.journal_dirs(LOCALAPPDATA, [str(app.VersionNumber)]):
            paths.extend(report.list_journals(folder, LIMIT))
        sessions = report.load_sessions(paths, cache_path=os.path.join(app_dir(), "cache", "sessions.json"),
                                        current=app.RecordingJournalFilename)
        return report.build_rows(sessions)
    except Exception:   # noqa: BLE001 - the badges are a bonus, the list still works
        log("Restore Points: could not read journals:\n" + traceback.format_exc())
        return []


def collect():
    settings = snapshots.load_settings(app_dir())
    snaps = snapshots.list_snapshots(settings["folder"])
    model, mine, backups = "", [], []
    doc = uiapp.ActiveUIDocument.Document if uiapp.ActiveUIDocument else None
    if doc is not None and not doc.IsFamilyDocument:
        name, identity, src, _ = snaphook.source(doc)
        model = name
        folder = os.path.normcase(snapshots.model_folder(settings["folder"], name, identity))
        mine = [s for s in snaps if os.path.normcase(s["folder"]) == folder]
        if not getattr(doc, "IsModelInCloud", False):
            backups = snapshots.revit_backups(doc.PathName)
    others = [s for s in snaps if s not in mine]
    items = snapshots.mark_crashes(mine + backups + others, crash_rows())
    return items, model


def do_restore(snap):
    dest = snapshots.restore_folder(snap, documents())
    path = snapshots.restore(snap, dest, time.strftime("%Y-%m-%dT%H:%M:%S"))
    log("Restore Points: restored %s to %s" % (snap["path"], path))
    return path


def open_restored(path):
    from Autodesk.Revit.DB import (BasicFileInfo, DetachFromCentralOption, ModelPathUtils,
                                   OpenOptions)
    opts = OpenOptions()
    try:
        if BasicFileInfo.Extract(path).IsWorkshared:
            opts.DetachFromCentralOption = DetachFromCentralOption.DetachAndPreserveWorksets
    except Exception:   # noqa: BLE001
        opts.DetachFromCentralOption = DetachFromCentralOption.DetachAndPreserveWorksets
    uiapp.OpenAndActivateDocument(ModelPathUtils.ConvertUserVisiblePathToModelPath(path), opts, False)


def plain(items, model):
    if not items:
        forms.alert(view.restore_intro(0, model))
        return None
    cards = [view.restore_card(s) for s in items]
    labels = ["%s  |  %s  |  %s%s" % (c["title"], c["model"], c["sub"],
                                      ("  |  " + c["badge"]) if c["badge"] else "") for c in cards]
    picked = forms.SelectFromList.show(labels, title="Restore Points: restore as a new file",
                                       button_name="Restore", multiselect=False, width=900)
    if not picked:
        return None
    path = do_restore(items[labels.index(picked)])
    if forms.alert("Restored as a new file:\n%s\n\nOpen it now?" % path, yes=True, no=True):
        return ("open", path)
    return None


def main():
    items, model = collect()
    try:
        from crashdetector import ui
        win = ui.RestoreWindow(items, model, do_restore)
    except Exception:   # noqa: BLE001 - never leave the user with nothing
        log("Restore Points window failed, using plain lists:\n" + traceback.format_exc())
        result = plain(items, model)
    else:
        win.show_dialog()
        result = win.result
    if result and result[0] == "open":
        open_restored(result[1])


try:
    main()
except:   # noqa: E722 - .NET errors too; never let the button take Revit down; show and log it
    log("Restore Points failed:\n" + traceback.format_exc())
    forms.alert("Restore Points hit an error. Details are in %LOCALAPPDATA%\\CrashDetector\\log.txt.")
