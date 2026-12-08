# -*- coding: utf-8 -*-
"""Small Revit helpers for the live-warning hooks (pyRevit IronPython only).

Everything here must be quick and must never raise into Revit.
"""
import time
import traceback

from crashdetector import watch
from crashdetector.log import app_dir, log


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def model_name(doc):
    path = doc.PathName or ""
    name = path.replace("\\", "/").split("/")[-1] if path else ""
    return name or (doc.Title if doc.Title.lower().endswith(".rvt") else doc.Title + ".rvt")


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


def link_names(doc):
    from Autodesk.Revit.DB import FilteredElementCollector, RevitLinkType, Element
    out = []
    for lt in FilteredElementCollector(doc).OfClass(RevitLinkType):
        n = Element.Name.__get__(lt) or ""
        out.append(n if n.lower().endswith(".rvt") else n + ".rvt")
    return out


def notify(messages):
    """Quiet Windows notifications; never a dialog that stops work."""
    if not messages:
        return
    try:
        from pyrevit import forms
        for m in messages:
            forms.toast(m, title="CrashDetector", appid="CrashDetector")
    except Exception:   # noqa: BLE001
        log("Live warning could not be shown: %s" % " | ".join(messages))


def guarded(name, fn):
    """Run fn under the safety guard: off switch, error and slowness breaker.
    Never raises, whatever happens inside."""
    try:
        from crashdetector import guard
        folder = app_dir()
        if guard.is_off(folder):
            return
        today = time.strftime("%Y-%m-%d")
        g = guard.load(folder)
        if not guard.allowed(g, name, today):
            return
        t0 = time.time()
        ok = True
        try:
            fn()
        except:   # noqa: E722 - .NET errors too; a hook must never break Revit
            ok = False
            log("Hook %s failed:\n%s" % (name, traceback.format_exc()))
        msg = guard.record(g, name, today, ok, (time.time() - t0) * 1000.0)
        guard.save(folder, g)
        if msg:
            log(msg)
            notify([msg])
    except:   # noqa: E722
        pass


def run(name, body):
    """Live-warning hook: settings, index and state around body, under the guard."""
    def go():
        folder = app_dir()
        settings = watch.load_settings(folder)
        if not settings.get("enabled", True):
            return
        state = watch.load_state(folder)
        msgs = body(settings, watch.load_index(folder), state) or []
        watch.save_state(folder, state)
        notify(msgs)
    guarded(name, go)


# ------------------------------------------------------------- hook bodies

def view_activated(args):
    def body(settings, index, state):
        v = args.CurrentActiveView
        doc = args.Document
        if v is None or doc is None or doc.IsFamilyDocument:
            return []
        try:
            vid = v.Id.Value
        except AttributeError:   # Revit 2023 and older
            vid = v.Id.IntegerValue
        return watch.on_view(index, state, settings, model_name(doc), vid,
                             now(), ram=ram, workshared=doc.IsWorkshared)
    run("view-activated", body)


def doc_opened(args):
    def body(settings, index, state):
        doc = args.Document
        if doc is None or doc.IsFamilyDocument:
            return []
        try:
            links = link_names(doc)
        except Exception:   # noqa: BLE001
            links = []
        return watch.on_opened(index, state, settings, model_name(doc), links, now())
    run("doc-opened", body)


def doc_synced(args):
    def body(settings, index, state):
        if args.Document is not None:
            watch.on_synced(state, model_name(args.Document), now())
        return []
    run("doc-synced", body)
    restore_point(args, "sync")


def restore_point(args, kind):
    def go():
        from crashdetector import snaphook
        snaphook.take(args.Document, kind)
    guarded("restore-points", go)
