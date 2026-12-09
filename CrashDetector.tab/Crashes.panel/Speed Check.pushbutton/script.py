# -*- coding: utf-8 -*-
"""Speed Check: what makes Revit slow here, from the timings in the journals.
Reading and judging: crashdetector.speed (pure, tested). Add-ins on and off:
crashdetector.addins. Old cloud caches: crashdetector.tidy. Never changes a model.
"""
import os
import time
import traceback

from pyrevit import forms

from crashdetector import addins, cloudcache, report, speed, tidy
from crashdetector.log import app_dir, log

uiapp = __revit__                                # noqa: F821 (pyRevit global)
app = uiapp.Application
LOCALAPPDATA = os.environ.get("LOCALAPPDATA", "")
APPDATA = os.environ.get("APPDATA", "")
PROGRAMDATA = os.environ.get("PROGRAMDATA", "C:\\ProgramData")
VERSION = str(app.VersionNumber)
OFF_ROOT = os.path.join(app_dir(), "disabled-addins")
BACKUPS = os.path.join(app_dir(), "cache-backup")


def model_file_name(doc):
    path = doc.PathName or ""
    name = path.replace("\\", "/").split("/")[-1] if path else ""
    return name or (doc.Title if doc.Title.lower().endswith(".rvt") else doc.Title + ".rvt")


def open_cloud_guids():
    out = set()
    for doc in app.Documents:
        try:
            if doc.IsModelInCloud:
                out.add(str(doc.GetCloudModelPath().GetModelGUID()).lower())
        except Exception:   # noqa: BLE001
            pass
    return out


def cloud_names():
    """{model_guid: name} from the journals Crash Report and friends already read."""
    try:
        cached = report.load_cache(os.path.join(app_dir(), "cache", "sessions.json"))
        sessions = [v["session"] for v in cached.values()]
        return dict((e["model_guid"], e["name"]) for e in cloudcache.known_cloud_models(sessions))
    except Exception:   # noqa: BLE001 - names are a bonus
        return {}


def caches():
    def size(g, pg):
        return sum(it["size"] or 0 for it in cloudcache.find_cache_items(LOCALAPPDATA, VERSION, g, pg))
    try:
        stale = tidy.stale_caches(cloudcache.list_cached_models(LOCALAPPDATA, VERSION), cloud_names(),
                                  open_cloud_guids(), sizes=size)
    except Exception:   # noqa: BLE001
        log("Speed Check: could not list caches:\n" + traceback.format_exc())
        stale = []
    try:
        old = tidy.old_backups(cloudcache.list_backups(BACKUPS))
        for b in old:
            b["size"] = tidy.folder_size(b["folder"])
    except Exception:   # noqa: BLE001
        old = []
    return stale, old


def check():
    doc = uiapp.ActiveUIDocument.Document if uiapp.ActiveUIDocument else None
    model, warnings = None, None
    if doc is not None and not doc.IsFamilyDocument:
        model = model_file_name(doc)
        try:
            warnings = len(list(doc.GetWarnings()))
        except Exception:   # noqa: BLE001
            warnings = None
    paths = report.recent_journals(LOCALAPPDATA, [VERSION], "speed")
    with forms.ProgressBar(title="Reading timings ({value} of {max_value})") as pb:
        journals = speed.load(paths, cache_path=os.path.join(app_dir(), "cache", "speed.json"),
                              on_progress=lambda i, n: pb.update_progress(i + 1, n))
    summary = speed.summarize(journals, model)
    cards = speed.findings(summary, model, warnings)
    off = speed.addins_off_card([e for e in addins.load_record(OFF_ROOT) if e.get("version") == VERSION])
    stale, old = caches()
    tidy_card = speed.cache_card(stale, old, cloudcache.human_size, tidy.STALE_DAYS, tidy.BACKUP_DAYS)
    cards += [c for c in (off, tidy_card) if c]
    state = {"summary": summary, "stale": stale, "old": old}
    return speed.result(cards, model, len(journals)), state


def addin_off(name, state):
    a = state["summary"]["addins"].get(name) or {}
    found = addins.find(name, state["summary"]["manifests"].get(name), a.get("assembly", ""),
                        addins.addin_dirs(APPDATA, PROGRAMDATA, VERSION))
    if not found:
        return "Could not find where %s is installed, so it was not switched off." % name
    also = [n for n in found["names"] if n != name]
    msg = "Switch off %s?\n\n%s" % (name, found["path"])
    if also:
        msg += "\n\nThe same file also starts: %s. They go off together." % ", ".join(also)
    msg += "\n\nIt takes effect next time Revit starts. You can switch it back on here."
    if not forms.alert(msg, yes=True, no=True):
        return ""
    try:
        addins.switch_off(found, OFF_ROOT, VERSION, name)
    except Exception as err:   # noqa: BLE001
        log("Speed Check: could not switch off %s:\n%s" % (name, traceback.format_exc()))
        return "Not switched off: " + addins.why_not(err)
    log("Speed Check: switched off %s (%s)" % (name, found["path"]))
    return "Switched off %s. Restart Revit to start without it." % name


def addin_on(to):
    for e in addins.load_record(OFF_ROOT):
        if e.get("to") == to:
            try:
                addins.switch_on(e, OFF_ROOT)
            except Exception as err:   # noqa: BLE001
                return "Not switched back on: " + addins.why_not(err)
            log("Speed Check: switched %s back on" % e["name"])
            return "%s is back. Restart Revit to load it." % e["name"]
    return "Nothing to switch back on."


def caches_aside(state):
    stale = state["stale"]
    if not stale:
        return ""
    if not forms.alert("Move %d old cloud model cop%s aside?\n\n%s\n\nRevit downloads a fresh copy when you "
                       "open one again. Unsynced changes stay in the backup for %d days." % (
                           len(stale), "y" if len(stale) == 1 else "ies",
                           "\n".join(e["name"] for e in stale[:12]), tidy.BACKUP_DAYS), yes=True, no=True):
        return ""
    moved, failed = 0, []
    for e in stale:
        try:
            items = cloudcache.find_cache_items(LOCALAPPDATA, VERSION, e["model_guid"], e["project_guid"],
                                                include_links=False)
            folder, plan = cloudcache.plan_reset(items, LOCALAPPDATA, BACKUPS, e["name"])
            cloudcache.execute(folder, plan, e["name"])
            moved += 1
        except Exception:   # noqa: BLE001 - one in use must not stop the rest
            log("Speed Check: could not move cache of %s:\n%s" % (e["name"], traceback.format_exc()))
            failed.append(e["name"])
    note = "Moved %d aside." % moved
    if failed:
        note += " Still in use, left as they were: %s." % ", ".join(failed)
    return note


def backups_empty(state):
    old = state["old"]
    if not old:
        return ""
    if not forms.alert("Delete %d backup%s older than %d days?\n\n%s\n\nThis can't be undone." % (
            len(old), "" if len(old) == 1 else "s", tidy.BACKUP_DAYS,
            "\n".join("%s (%d days)" % (b["model"], b["age_days"]) for b in old[:12])), yes=True, no=True):
        return ""
    done = 0
    for b in old:
        try:
            tidy.empty_backup(b["folder"], BACKUPS)
            done += 1
        except Exception:   # noqa: BLE001
            log("Speed Check: could not empty %s:\n%s" % (b["folder"], traceback.format_exc()))
    return "Deleted %d old backup%s." % (done, "" if done == 1 else "s")


def open_view(title):
    from Autodesk.Revit.DB import FilteredElementCollector, View
    uidoc = uiapp.ActiveUIDocument
    if uidoc is None:
        return
    name = title.split(": ", 1)[-1].strip()
    for v in FilteredElementCollector(uidoc.Document).OfClass(View):
        if not v.IsTemplate and v.Name == name:
            try:
                uidoc.ActiveView = v
            except Exception:   # noqa: BLE001 - some contexts only allow a request
                uidoc.RequestViewChange(v)
            return
    forms.alert("%s is not in this model any more." % title)


def main():
    result, state = check()
    from crashdetector import ui
    holder = {"state": state}

    def stamp():
        return time.strftime("%H:%M")

    def on_action(act, win):
        st = holder["state"]
        if act["id"] == "open_view":
            win.after = act
            win.Close()
            return
        note = {"addin_off": lambda: addin_off(act["name"], st),
                "addin_on": lambda: addin_on(act["to"]),
                "caches_aside": lambda: caches_aside(st),
                "backups_empty": lambda: backups_empty(st)}.get(act["id"], lambda: "")()
        if note:
            res, holder["state"] = check()
            win.load(res, stamp())
            win.note(note)

    def on_rerun(win):
        res, holder["state"] = check()
        win.load(res, stamp())
        win.note("Checked again.")

    try:
        win = ui.SpeedWindow(result, on_action, on_rerun, stamp())
    except Exception:   # noqa: BLE001 - never leave the user with nothing
        log("Speed Check window failed, using the output window:\n" + traceback.format_exc())
        from pyrevit import script
        out = script.get_output()
        out.set_title("Speed Check")
        out.print_md("## %s %s" % (result["headline"], result["headline_grey"]))
        for c in result["checks"]:
            out.print_md("**%s** %s %s" % (c["title"], c["detail"], c["fix"]))
        return
    win.show_dialog()
    if win.after and win.after.get("id") == "open_view":
        open_view(win.after["view"])


try:
    main()
except:   # noqa: E722 - .NET errors too; never let the button take Revit down; show and log it
    log("Speed Check failed:\n" + traceback.format_exc())
    forms.alert("Speed Check hit an error. Details are in %LOCALAPPDATA%\\CrashDetector\\log.txt.")
