# -*- coding: utf-8 -*-
"""Take a restore point after a save or sync (pyRevit IronPython only).

The hook only decides and starts a copy in its own hidden Windows process,
then returns. Revit never waits for the copy and never sees an error.
"""
import os
import time
import traceback

from crashdetector import snapshots
from crashdetector.log import app_dir, log


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _session(doc):
    try:
        path = doc.Application.RecordingJournalFilename or ""
        name = os.path.basename(path)
        return name[:-4] if name.lower().endswith(".txt") else name
    except Exception:   # noqa: BLE001
        return "session"


def source(doc):
    """(model_name, identity, local file to copy, folder to restore into)."""
    from crashdetector import cloudcache
    from crashdetector.hookutil import model_name
    name = model_name(doc)
    if getattr(doc, "IsModelInCloud", False):
        cp = doc.GetCloudModelPath()
        mg = str(cp.GetModelGUID())
        pg = str(cp.GetProjectGUID())
        local = ""
        version = str(doc.Application.VersionNumber)
        for it in cloudcache.find_cache_items(os.environ.get("LOCALAPPDATA", ""), version, mg, pg,
                                              include_links=False, include_pac=False):
            if it["kind"] == "local":
                local = it["path"]
        return name, "cloud:%s/%s" % (pg, mg), local, ""
    path = doc.PathName or ""
    identity = path
    try:
        if doc.IsWorkshared:
            from Autodesk.Revit.DB import ModelPathUtils
            central = doc.GetWorksharingCentralModelPath()
            if central is not None:
                identity = ModelPathUtils.ConvertModelPathToUserVisiblePath(central) or path
    except Exception:   # noqa: BLE001
        pass
    return name, identity, path, os.path.dirname(path)


def _free_bytes(folder):
    try:
        from System.IO import DriveInfo, Path
        return DriveInfo(Path.GetPathRoot(folder)).AvailableFreeSpace
    except Exception:   # noqa: BLE001
        return None


def _start(command):
    from System.Diagnostics import Process, ProcessStartInfo, ProcessWindowStyle
    psi = ProcessStartInfo(command[0], " ".join(command[1:]))
    psi.CreateNoWindow = True
    psi.UseShellExecute = False
    psi.WindowStyle = ProcessWindowStyle.Hidden
    p = Process.Start(psi)
    try:   # a copy must not compete with Revit for the disk and CPU
        from System.Diagnostics import ProcessPriorityClass
        p.PriorityClass = ProcessPriorityClass.BelowNormal
    except Exception:   # noqa: BLE001
        pass


def take(doc, kind):
    """Called from the doc-saved and doc-synced hooks, inside hookutil.guarded."""
    try:
        if doc is None or doc.IsFamilyDocument:
            return
        folder = app_dir()
        settings = snapshots.load_settings(folder)
        if not settings.get("enabled", True):
            return
        name, identity, src, restore_dir = source(doc)
        root = settings["folder"]
        free = _free_bytes(root)
        budget = snapshots.budget_bytes(settings, free, snapshots.used_bytes(root))
        plan, why = snapshots.plan_snapshot(settings, name, identity, src, _now(), _session(doc), kind,
                                            free_bytes=free, budget=budget)
        if plan is None:
            if why not in ("too soon", "off"):
                log("Restore point skipped for %s: %s" % (name, why))
            return
        snapshots.write_source(plan["folder"], {"model": name, "origin": identity,
                                                "restore_dir": restore_dir})
        old = snapshots.cleanup_plan(root, int(settings.get("keep_per_model", 3)), budget, _now(),
                                     float(settings.get("max_age_days", 7)))
        snapshots.apply_cleanup(root, old)
        _start(plan["command"])
    except Exception:   # noqa: BLE001 - logged here, counted by hookutil.guarded
        log("Restore point failed:\n%s" % traceback.format_exc())
        raise
