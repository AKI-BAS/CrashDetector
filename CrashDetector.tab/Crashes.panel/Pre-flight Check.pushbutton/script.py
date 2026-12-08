# -*- coding: utf-8 -*-
"""Pre-flight Check: before you work, look at the open model and this PC for
the things that made Revit fail before. Judging lives in crashdetector.preflight
(pure, tested); this script only collects facts from Revit and Windows.
"""
import os
import time
import traceback

# The window stays open after this script ends; pyRevit must keep the engine alive.
__persistentengine__ = True

from pyrevit import forms, script

from crashdetector import cloudcache, preflight, report, resetflow, watch
from crashdetector.log import app_dir, log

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
        parts = []
        try:
            if el.Category is not None:
                parts.append(el.Category.Name)
        except Exception:   # noqa: BLE001
            pass
        try:
            from Autodesk.Revit.DB import Element
            name = Element.Name.__get__(el) or ""
            if name and name not in parts:
                parts.append(name)
        except Exception:   # noqa: BLE001
            pass
        return True, ": ".join(parts)
    return run


def load_rows():
    paths = report.recent_journals(LOCALAPPDATA, [str(app.VersionNumber)], "preflight")
    with forms.ProgressBar(title="Reading journals ({value} of {max_value})") as pb:
        sessions = report.load_sessions(
            paths, cache_path=os.path.join(app_dir(), "cache", "sessions.json"),
            current=app.RecordingJournalFilename, quick=True,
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


KEY = "CrashDetector.PreflightWindow"


def open_window():
    """The Pre-flight window if it is still open (it is kept between clicks)."""
    try:
        from System import AppDomain
        w = AppDomain.CurrentDomain.GetData(KEY)
        if w is not None and w.IsVisible:
            return w
    except Exception:   # noqa: BLE001
        pass
    return None


def check(uiapp_):
    """Collect facts from Revit and this PC, judge them. (result, sessions)."""
    uidoc = uiapp_.ActiveUIDocument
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
    return preflight.run(facts, rows, cloudcache.known_cloud_models(sessions)), sessions


def show_in_view(uidoc, act):
    """Open the view and select the items in it. Returns a short note."""
    from System.Collections.Generic import List
    from Autodesk.Revit.DB import ElementId
    doc = uidoc.Document
    opened = ""
    vid = act.get("view_id")
    if vid:
        v = doc.GetElement(element_id(vid))
        if v is None:
            return "That view is no longer in the model."
        try:
            uidoc.ActiveView = v
        except Exception:   # noqa: BLE001 - some contexts only allow a request
            uidoc.RequestViewChange(v)
        opened = v.Name
    ids = List[ElementId]()
    for n in act.get("element_ids") or ([act["element_id"]] if act.get("element_id") else []):
        if doc.GetElement(element_id(n)) is not None:
            ids.Add(element_id(n))
    if ids.Count:
        uidoc.Selection.SetElementIds(ids)
        try:
            uidoc.ShowElements(ids)
        except Exception:   # noqa: BLE001 - not every element can be shown in this view
            pass
    if opened and ids.Count:
        return "Opened %s and selected %d item%s. It is highlighted in the view." % (
            opened, ids.Count, "" if ids.Count == 1 else "s")
    if opened:
        return "Opened %s." % opened
    return "Selected %d item%s." % (ids.Count, "" if ids.Count == 1 else "s")


def make_window(result, sessions):
    """A modeless window: its buttons queue work through an ExternalEvent,
    because Revit only takes API calls from a modeless window that way."""
    from Autodesk.Revit.UI import IExternalEventHandler, ExternalEvent
    from crashdetector import ui

    class Handler(IExternalEventHandler):
        def __init__(self):
            self.job = None

        def Execute(self, uiapp_):
            job, self.job = self.job, None
            if job is None:
                return
            try:
                job(uiapp_)
            except:   # noqa: E722 - .NET errors too; never let this reach Revit
                log("Pre-flight action failed:\n" + traceback.format_exc())
                try:
                    state["win"].note("That did not work. Details are in "
                                      "%LOCALAPPDATA%\\CrashDetector\\log.txt.")
                except Exception:   # noqa: BLE001
                    pass

        def GetName(self):
            return "CrashDetector Pre-flight"

    handler = Handler()
    event = ExternalEvent.Create(handler)
    state = {"sessions": sessions, "model": result.get("model")}

    def queue(job):
        handler.job = job
        event.Raise()

    def on_action(act, win):
        def job(uiapp_):
            uidoc = uiapp_.ActiveUIDocument
            if uidoc is None or model_file_name(uidoc.Document).lower() != (state["model"] or "").lower():
                win.note("Switch back to %s first, or click Run again for the model you have open."
                         % state["model"])
                return
            if act["id"] in ("show_in_view", "select", "open_view"):
                if act["id"] == "open_view":
                    act = dict(act, view_id=act.get("element_id"), element_ids=[], element_id=None)
                win.note(show_in_view(uidoc, act))
            elif act["id"] == "reset":
                flow = resetflow.Flow(state["sessions"], LOCALAPPDATA, str(app.VersionNumber),
                                      os.path.join(app_dir(), "cache-backup"), open_cloud_guids, log)
                ui.ResetWindow(flow, preselect_guid=act.get("target_guid")).show_dialog()
        win.note("Working...", PENCIL_GREY)
        queue(job)

    def on_rerun(win):
        def job(uiapp_):
            if uiapp_.ActiveUIDocument is None:
                win.note("Open a model first.")
                return
            res, sess = check(uiapp_)
            state["sessions"], state["model"] = sess, res.get("model")
            win.load(res, time.strftime("%H:%M"))
            win.note("Checked again.")
        win.note("Checking again...", PENCIL_GREY)
        queue(job)

    win = ui.PreflightWindow(result, on_action=on_action, on_rerun=on_rerun,
                             checked_at=time.strftime("%H:%M"))
    state["win"] = win
    win.cd_keep = (handler, event)          # keep them alive as long as the window
    return win


PENCIL_GREY = "#8A8880"


def main():
    w = open_window()
    if w is not None:                       # already open: bring it back, don't read again
        try:
            from System.Windows import WindowState
            if w.WindowState == WindowState.Minimized:
                w.WindowState = WindowState.Normal
        except Exception:   # noqa: BLE001
            pass
        w.Activate()
        return
    if uiapp.ActiveUIDocument is None:
        forms.alert("Open a model first, then run the Pre-flight Check.")
        return
    result, sessions = check(uiapp)
    try:
        win = make_window(result, sessions)
        from System import AppDomain
        AppDomain.CurrentDomain.SetData(KEY, win)
        win.show()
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
