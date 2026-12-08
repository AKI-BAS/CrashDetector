# -*- coding: utf-8 -*-
"""Pre-flight Check: before you work, look at the open model and this PC for
the things that made Revit fail before. Judging lives in crashdetector.preflight
(pure, tested); this script only collects facts from Revit and Windows.
"""
import os
import traceback

from pyrevit import forms, script

from crashdetector import cloudcache, preflight, report, resetflow, watch
from crashdetector.log import app_dir, log

LIMIT = 60

uiapp = __revit__                                # noqa: F821 (pyRevit global)
app = uiapp.Application
LOCALAPPDATA = os.environ.get("LOCALAPPDATA", "")


def model_file_name(doc):
    path = doc.PathName or ""
    name = path.replace("\\", "/").split("/")[-1] if path else ""
    return name or (doc.Title if doc.Title.lower().endswith(".rvt") else doc.Title + ".rvt")


def element_id(n):
    from System import Int64
    from Autodesk.Revit.DB import ElementId
    return ElementId(Int64(n))


def ram():
    try:
        import clr
        clr.AddReference("Microsoft.VisualBasic")
        from Microsoft.VisualBasic.Devices import ComputerInfo
        ci = ComputerInfo()
        return {"free_mb": float(ci.AvailablePhysicalMemory) / 1048576.0,
                "total_mb": float(ci.TotalPhysicalMemory) / 1048576.0}
    except Exception:   # noqa: BLE001
        return None


def links(doc):
    from Autodesk.Revit.DB import FilteredElementCollector, RevitLinkType, Element
    out = []
    for lt in FilteredElementCollector(doc).OfClass(RevitLinkType):
        item = {"name": Element.Name.__get__(lt), "guid": ""}
        try:
            mp = lt.GetExternalFileReference().GetPath()
            if mp.CloudPath:
                item["guid"] = str(mp.GetModelGUID()).lower()
        except Exception:   # noqa: BLE001 - local links have no cloud guid
            pass
        if not item["name"].lower().endswith(".rvt"):
            item["name"] += ".rvt"
        out.append(item)
    return out


def lookup(doc):
    def run(n):
        el = doc.GetElement(element_id(n))
        if el is None:
            return False, ""
        try:
            from Autodesk.Revit.DB import Element
            return True, Element.Name.__get__(el) or ""
        except Exception:   # noqa: BLE001
            return True, ""
    return run


def load_rows():
    paths = []
    for _, folder in report.journal_dirs(LOCALAPPDATA, [str(app.VersionNumber)]):
        paths.extend(report.list_journals(folder, LIMIT))
    with forms.ProgressBar(title="Reading journals ({value} of {max_value})") as pb:
        sessions = report.load_sessions(
            paths, cache_path=os.path.join(app_dir(), "cache", "sessions.json"),
            current=app.RecordingJournalFilename,
            on_progress=lambda i, n: pb.update_progress(i + 1, n))
    rows = report.build_rows(sessions)
    watch.save_index(app_dir(), rows, cloudcache.known_cloud_models(sessions))
    return sessions, rows


def running_addins(sessions):
    cur = os.path.normcase(app.RecordingJournalFilename or "")
    for s in sessions:
        if os.path.normcase(s.get("journal_path") or "") == cur:
            return [a["name"] for a in s.get("addins", []) if a.get("started", True)]
    return []


def open_cloud_guids():
    guids = set()
    for d in app.Documents:
        try:
            if d.IsModelInCloud:
                guids.add(str(d.GetCloudModelPath().GetModelGUID()).lower())
        except Exception:   # noqa: BLE001
            pass
    return guids


def on_action(uidoc, sessions):
    doc = uidoc.Document

    def run(act, window):
        if act["id"] == "select":
            from System.Collections.Generic import List
            from Autodesk.Revit.DB import ElementId
            ids = List[ElementId]()
            ids.Add(element_id(act["element_id"]))
            uidoc.Selection.SetElementIds(ids)
            try:
                uidoc.ShowElements(ids)
            except Exception:   # noqa: BLE001 - not every element can be shown in this view
                pass
            window.Close()
        elif act["id"] == "open_view":
            v = doc.GetElement(element_id(act["element_id"]))
            if v is not None:
                uidoc.RequestViewChange(v)
            window.Close()
        elif act["id"] == "reset":
            from crashdetector import ui
            flow = resetflow.Flow(sessions, LOCALAPPDATA, str(app.VersionNumber),
                                  os.path.join(app_dir(), "cache-backup"), open_cloud_guids, log)
            ui.ResetWindow(flow, preselect_guid=act.get("target_guid")).show_dialog()
    return run


def main():
    uidoc = uiapp.ActiveUIDocument
    if uidoc is None:
        forms.alert("Open a model first, then run the Pre-flight Check.")
        return
    doc = uidoc.Document
    sessions, rows = load_rows()
    facts = {"model": model_file_name(doc), "ram": ram(), "links": [], "addins": [],
             "lookup": lookup(doc), "warnings": None}
    try:
        facts["warnings"] = len(list(doc.GetWarnings()))
    except Exception:   # noqa: BLE001
        pass
    try:
        facts["links"] = links(doc)
    except Exception:   # noqa: BLE001
        log("Pre-flight: could not list links:\n" + traceback.format_exc())
    facts["addins"] = running_addins(sessions)
    result = preflight.run(facts, rows, cloudcache.known_cloud_models(sessions))
    try:
        from crashdetector import ui
        ui.PreflightWindow(result, on_action=on_action(uidoc, sessions)).show_dialog()
    except Exception:   # noqa: BLE001 - never leave the user with nothing
        log("Pre-flight window failed, using the output window:\n" + traceback.format_exc())
        out = script.get_output()
        out.set_title("Pre-flight Check")
        out.print_md("## " + result["headline"])
        for c in result["checks"]:
            out.print_md("**%s** (%s): %s %s" % (c["title"], c["status"], c["detail"], c["fix"]))


try:
    main()
except:   # noqa: E722 - .NET errors too; never let the button take Revit down; show and log it
    log("Pre-flight Check failed:\n" + traceback.format_exc())
    forms.alert("Pre-flight Check hit an error. Details are in %LOCALAPPDATA%\\CrashDetector\\log.txt.")
