# -*- coding: utf-8 -*-
"""Reset Local Copy: move one cloud model's Collaboration Cache to a backup
folder so Revit downloads a fresh copy. Shift+Click: undo a reset.

Thin Revit/pyRevit wrapper around crashdetector.cloudcache (pure, tested).
"""
import os
import time
import traceback

from pyrevit import forms

from crashdetector import cloudcache, report
from crashdetector.log import app_dir, log

app = __revit__.Application                      # noqa: F821 (pyRevit global)
shift = __shiftclick__                           # noqa: F821 (pyRevit global)

LOCALAPPDATA = os.environ.get("LOCALAPPDATA", "")
BACKUP_ROOT = os.path.join(app_dir(), "cache-backup")


def _day(iso):
    return (iso or "")[:10] or "?"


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


def choices(version):
    dirs = report.journal_dirs(LOCALAPPDATA, [version])
    paths = []
    for _, folder in dirs:
        paths.extend(report.list_journals(folder))
    with forms.ProgressBar(title="Reading journals ({value} of {max_value})") as pb:
        sessions = report.load_sessions(
            paths, cache_path=os.path.join(app_dir(), "cache", "sessions.json"),
            current=app.RecordingJournalFilename,
            on_progress=lambda i, n: pb.update_progress(i + 1, n))
    rows = []
    known = set()
    for m in cloudcache.known_cloud_models(sessions):
        items = cloudcache.find_cache_items(LOCALAPPDATA, version, m["model_guid"],
                                            m["project_guid"])
        known.add(m["model_guid"])
        if not items:
            continue
        size = sum(i["size"] for i in items)
        flag = ("DAMAGED, FAILED TO LOAD %s  |  " % _day(m["corrupt_seen"])) if m["corrupt_seen"] else ""
        label = "%s%s%s  |  %s  |  last used %s  |  %s cached" % (
            flag, m["name"], " (link)" if m.get("as_link") else "",
            m["project_name"] or "project", _day(m["last_seen"]), cloudcache.human_size(size))
        rows.append((not m["corrupt_seen"], label, m, items))
    for c in cloudcache.list_cached_models(LOCALAPPDATA, version):
        if c["model_guid"] in known:
            continue
        items = cloudcache.find_cache_items(LOCALAPPDATA, version, c["model_guid"],
                                            c["project_guid"])
        label = "Name unknown (id %s)  |  changed %s  |  %s cached" % (
            c["model_guid"][:8], time.strftime("%Y-%m-%d", time.localtime(c["modified"])),
            cloudcache.human_size(sum(i["size"] for i in items)))
        m = {"name": "model " + c["model_guid"][:8], "model_guid": c["model_guid"],
             "project_guid": c["project_guid"]}
        rows.append((True, label, m, items))
    rows.sort(key=lambda r: r[0])        # models Revit called corrupt first
    return [(label, m, items) for _, label, m, items in rows]


def reset(version):
    rows = choices(version)
    if not rows:
        forms.alert("No cloud models found in your Revit %s cache." % version)
        return
    by_label = dict((r[0], r) for r in rows)
    picked = forms.SelectFromList.show(
        [r[0] for r in rows], title="Reset Local Copy: pick the model that won't open",
        button_name="Next", multiselect=False, width=900)
    if not picked:
        return
    _, model, items = by_label[picked]

    if model["model_guid"] in open_cloud_guids():
        forms.alert("%s is open in Revit right now. Close it first (sync if you can), "
                    "then run Reset Local Copy again." % model["name"])
        return

    folder, plan = cloudcache.plan_reset(items, LOCALAPPDATA, BACKUP_ROOT, model["name"])
    listing = "\n".join(cloudcache.describe(items, LOCALAPPDATA))
    ok = forms.alert(
        "Move your local copy of %s out of the Revit cache?" % model["name"],
        sub_msg=("These will be MOVED (not deleted) to:\n%s\n\n%s\n\n"
                 "Next time you open the model from ACC, Revit downloads a fresh copy.\n"
                 "Changes you had not synced stay in the backup folder but will NOT be "
                 "in the model you open. Shift+Click the button to undo." % (folder, listing)),
        yes=True, no=True)
    if not ok:
        return
    try:
        cloudcache.execute(folder, plan, model)
    except Exception as err:   # noqa: BLE001
        log("Reset Local Copy: move failed, rolled back:\n" + traceback.format_exc())
        forms.alert("Nothing was changed: a file is in use (%s).\n\nClose the model in every "
                    "Revit window, or restart Revit, and try again." % err)
        return
    log("Reset Local Copy: moved %d items for %s to %s" % (len(plan), model["name"], folder))
    forms.alert("Done. Your local copy of %s is in:\n%s\n\nNow open the model again from "
                "Autodesk Docs (Open > Autodesk Docs). Revit downloads a fresh copy, which "
                "can take a few minutes." % (model["name"], folder))


def undo():
    backups = cloudcache.list_backups(BACKUP_ROOT)
    if not backups:
        forms.alert("No resets to undo.")
        return
    labels = ["%s  |  %s" % (m.get("at", "?"), (m.get("model") or {}).get("name", "?"))
              for _, m in backups]
    picked = forms.SelectFromList.show(labels, title="Undo a Reset Local Copy",
                                       button_name="Undo", multiselect=False)
    if not picked:
        return
    folder, manifest = backups[labels.index(picked)]
    if not forms.alert("Put the old local copy of %s back?" % manifest["model"]["name"],
                       yes=True, no=True):
        return
    try:
        cloudcache.undo(folder, manifest)
    except Exception as err:   # noqa: BLE001
        log("Reset Local Copy undo failed:\n" + traceback.format_exc())
        forms.alert("Undo did not run: %s" % err)
        return
    forms.alert("The old local copy is back in the Revit cache.")


try:
    if shift:
        undo()
    else:
        reset(str(app.VersionNumber))
except Exception:   # never let the button take Revit down; show and log it
    log("Reset Local Copy failed:\n" + traceback.format_exc())
    forms.alert("Reset Local Copy hit an error. Details are in %LOCALAPPDATA%\\CrashDetector\\log.txt.")
