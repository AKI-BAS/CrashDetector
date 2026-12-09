# -*- coding: utf-8 -*-
"""Speed Check: how long Revit takes to start, open, sync, save and draw
views, read from the timings Revit writes into its journals.

PURE module: runs in pyRevit's IronPython 2.7 and in CPython 3 (tests).

Revit writes its own timings as lines like
    '  21.689422    2:<<FormOrAbandon::openFromModelPath [S:\\...\\Model.rvt]
    '  17.259449   1:<<DesktopStorageLogic::onFileSaveToCentral Save to Central
    '   3.764993      4:<<loadLinkedDocuments [1]
    ' [Jrn.ViewOpen] ... TimeSpent_createNewCView: 5.093000 , ... TimeSpent_updateAllGReps: 0.114933
Add-ins log "Starting External Application: X" after their start-up code
ran, so a long stretch with no time stamp between two of those lines points
at the add-ins that started inside it (confirmed on journals 0160-0165).
"""
from __future__ import print_function

import io
import json
import os
import re

from crashdetector import journal, report

CACHE_VERSION = 1
SLOW_STRETCH = 3.0       # seconds of start-up with no time stamp worth naming
SLOW = {"startup": 30.0, "open": 30.0, "sync": 20.0, "save": 15.0, "view": 3.0}

RE_ELAPSED = re.compile(r"^\s*'\s*(\d+\.\d+)(!*)\s+(\d+):[<!]+(?:BIG_GAP\s+)?(.*?)\s*$")
RE_STAMP = re.compile(r"^\s*'[A-Z] (\d{2})-([A-Za-z]{3})-(\d{4}) (\d{2}):(\d{2}):(\d{2})\.(\d+);")
RE_PATH = re.compile(r"\[(.+?)\]\s*(?:/.*)?$")
RE_COUNT = re.compile(r"\[(\d+)\]")
RE_ADDIN = re.compile(r"API_SUCCESS \{ Starting External (?:DB )?Application: (.*?), Class: (.*?), "
                      r"Vendor : (.*?), Assembly: ([^,}]*)")
RE_MANIFEST = re.compile(r"\[Jrn\.AddInManifest\] Rvt\.Attr\.AddInManifest: (.*?) Rvt\.Attr\.AddInType: \w+ "
                         r"Rvt\.Attr\.AddInName: (.*?) Rvt\.Attr\.AddInId")
RE_ACTIVATE = re.compile(r'\[Jrn\.Activate\] Rvt\.Attr\.DocumentExpression: "\[(.*?)\]" '
                         r"Rvt\.Attr\.ViewTitleExpression: (.*?)\s*$")
RE_VIEWOPEN = re.compile(r"\[Jrn\.ViewOpen\] Rvt\.Attr\.ActiveViewType: (\w+).*?TimeSpent_createNewCView: ([\d.]+)"
                         r"(?:.*?TimeSpent_updateAllGReps: ([\d.]+))?")

WORDS = [b"openFromModelPath", b"openOntoDesktop", b"loadLinkedDocuments", b"onFileSaveToCentral",
         b"Save Document", b"[Jrn.ViewOpen]", b"[Jrn.Activate]", b"[Jrn.AddInManifest]",
         b"<<doModal", b"getSaveFileName"]
DIALOGS = ("doModal", "getSaveFileName")   # time spent in a dialog is the user's, not Revit's
STARTUP_END = b"doStartupWarnings"

AUTODESK_VENDORS = ("adsk", "autodesk", "rpca")


def _secs(m):
    mon = journal._MONTHS.get(m.group(2).lower()) or 1
    days = int(m.group(3)) * 372 + mon * 31 + int(m.group(1))
    return days * 86400 + int(m.group(4)) * 3600 + int(m.group(5)) * 60 + int(m.group(6)) + \
        float("0." + m.group(7))


def _name(path):
    return re.split(r"[\\/]", path or "")[-1]


def is_autodesk(vendor):
    v = (vendor or "").lower()
    return any(v.startswith(a) for a in AUTODESK_VENDORS)


def _read(path):
    """(startup lines, other timing lines) as text."""
    with io.open(path, "rb") as f:
        raw = f.read()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff") or b"\x00" in raw[:400]:
        text = raw.decode(journal.detect_encoding(raw), "replace")
        raw = text.encode("cp1252", "replace")
    cut = raw.find(STARTUP_END)
    if cut == -1:
        last = raw.rfind(b"Starting External")
        cut = raw.find(b"\n", last) if last != -1 else 0
    cut = raw.find(b"\n", cut) + 1 if cut > 0 else 0
    head = raw[:cut].decode("cp1252", "replace").splitlines()
    rest = [line.decode("cp1252", "replace") for _, line in report._lines_with(raw[cut:], WORDS)]
    return head, rest


def startup(lines):
    """Start-up from the journal's first lines: {secs, stretches, addins, manifests}.
    stretches: [{secs, addins: [names]}] longest first, only >= SLOW_STRETCH."""
    stamps = []      # (line index, seconds)
    addins = []      # (line index, name, vendor, assembly)
    end = None
    for i, line in enumerate(lines):
        m = RE_STAMP.match(line)
        if m:
            stamps.append((i, _secs(m)))
            if "doStartupWarnings" in line and end is None:
                end = _secs(m)
            continue
        a = RE_ADDIN.search(line)
        if a:
            addins.append((i, a.group(1).strip(), a.group(3).strip(), a.group(4).strip()))
    out = {"secs": 0.0, "stretches": [], "addins": [
        {"name": n, "vendor": v, "assembly": asm, "autodesk": is_autodesk(v)} for _, n, v, asm in addins]}
    if not stamps:
        return out
    if end is None and addins:
        after = [t for i, t in stamps if i > addins[-1][0]]
        end = after[0] if after else stamps[-1][1]
    out["secs"] = round(max(0.0, (end or stamps[-1][1]) - stamps[0][1]), 1)
    for k in range(1, len(stamps)):
        (i0, t0), (i1, t1) = stamps[k - 1], stamps[k]
        gap = t1 - t0
        if gap < SLOW_STRETCH:
            continue
        inside = [a for a in addins if i0 < a[0] < i1]
        nxt = [a for a in addins if a[0] > i1][:1]
        names = [a[1] for a in inside + nxt]
        if not names:
            continue
        out["stretches"].append({"secs": round(gap, 1), "addins": names, "line": i1 + 1})
    out["stretches"].sort(key=lambda s: s["secs"], reverse=True)
    return out


def events(lines):
    """Opens, syncs, saves and view openings from the timing lines.
    [{kind, model, secs, ...}] in journal order."""
    out = []
    model = ""
    view = ""
    links = None          # (secs, count) waiting for the open it belongs to
    last_open = None
    waits = []            # (depth, secs) of dialogs since the last step: not Revit's time

    def own(secs, depth):
        """A step's time without the dialogs that were open inside it."""
        inside = sum(w for d, w in waits if d > depth)
        del waits[:]
        return max(0.0, secs - inside)
    for line in lines:
        a = RE_ACTIVATE.search(line)
        if a:
            model, view = a.group(1), a.group(2)
            continue
        v = RE_VIEWOPEN.search(line)
        if v:
            secs = float(v.group(2)) + float(v.group(3) or 0)
            out.append({"kind": "view", "model": model, "view": view, "view_type": v.group(1),
                        "secs": round(secs, 2), "text": line.strip()[:300]})
            continue
        m = RE_ELAPSED.match(line)
        if not m or m.group(2):          # "!!!" lines are gaps inside a step, not a step
            continue
        secs, depth, what = float(m.group(1)), int(m.group(3)), m.group(4)
        if what.startswith(DIALOGS):
            waits.append((depth, secs))
        elif "loadLinkedDocuments" in what:
            c = RE_COUNT.search(what)
            links = (secs, int(c.group(1)) if c else 0)
        elif "openFromModelPath" in what:
            p = RE_PATH.search(what)
            path = p.group(1) if p else ""
            if depth >= 3 and last_open is None and links is None:
                continue                  # a nested open (a link): counted in the links time
            model = _name(path) or model
            secs = own(secs, depth)
            last_open = {"kind": "open", "model": model, "path": path, "secs": round(secs, 1),
                         "load_secs": round(secs, 1), "links_secs": round(links[0], 1) if links else 0.0,
                         "links": links[1] if links else 0, "view_secs": 0.0, "text": line.strip()[:300]}
            out.append(last_open)
            links = None
        elif "openOntoDesktop" in what:
            if last_open is not None and not last_open["view_secs"]:
                last_open["view_secs"] = round(secs, 1)
                last_open["secs"] = round(last_open["load_secs"] + secs, 1)
            last_open = None
        elif "onFileSaveToCentral" in what:
            secs = own(secs, depth)
            if secs >= 1:                 # less: the sync was cancelled in its dialog
                out.append({"kind": "sync", "model": model, "secs": round(secs, 1), "text": line.strip()[:300]})
        elif what.startswith("Save Document") and depth <= 1:
            secs = own(secs, depth)
            if secs >= 0.5:
                out.append({"kind": "save", "model": model, "secs": round(secs, 1), "text": line.strip()[:300]})
    return out


def manifests(lines):
    """{add-in name: manifest file name} from [Jrn.AddInManifest] lines."""
    out = {}
    for line in lines:
        m = RE_MANIFEST.search(line)
        if m:
            out[m.group(2).strip()] = m.group(1).strip()
    return out


def read_journal(path):
    """Everything Speed Check needs from one journal."""
    head, rest = _read(path)
    start = None
    for line in head[:200]:
        m = journal.RE_TIME.match(line)
        if m:
            start = journal._iso(m)
            break
    version = ""
    for line in head[:60]:
        r = journal.RE_RELEASE.match(line)
        if r:
            version = r.group(1)
            break
    return {"id": os.path.splitext(os.path.basename(path))[0], "path": path, "start": start,
            "revit_version": version, "startup": startup(head), "events": events(head + rest),
            "manifests": manifests(head + rest)}


def load(paths, cache_path=None, on_progress=None):
    """read_journal for each path, cached by file stamp."""
    cache = {}
    if cache_path and os.path.exists(cache_path):
        try:
            with io.open(cache_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if data.get("version") == CACHE_VERSION:
                cache = data.get("journals", {})
        except (ValueError, IOError, OSError):
            cache = {}
    out = []
    changed = False
    for i, p in enumerate(paths):
        if on_progress:
            on_progress(i, len(paths))
        key = os.path.normcase(os.path.abspath(p))
        try:
            stamp = report._stamp(p)
        except OSError:
            continue
        hit = cache.get(key)
        if hit and hit.get("stamp") == stamp:
            out.append(hit["data"])
            continue
        try:
            d = read_journal(p)
        except Exception:   # noqa: BLE001 - one bad journal must not stop the check
            continue
        cache[key] = {"stamp": stamp, "data": d}
        changed = True
        out.append(d)
    if changed and cache_path:
        try:
            folder = os.path.dirname(cache_path)
            if folder and not os.path.isdir(folder):
                os.makedirs(folder)
            text = json.dumps({"version": CACHE_VERSION, "journals": cache}, ensure_ascii=False)
            with io.open(cache_path, "w", encoding="utf-8") as f:
                f.write(text if not isinstance(text, bytes) else text.decode("utf-8"))
        except (IOError, OSError):
            pass
    return out


# ------------------------------------------------------------- summary

def _median(xs):
    xs = sorted(xs)
    if not xs:
        return 0.0
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0


def summarize(journals, model=None):
    """Numbers over many journals. model: name of the open model (or None):
    its numbers come first. Returns
    {startup: {median, max, runs, suspects: [{name, secs, times, vendor}]},
     models: [{model, opens, open_median, open_max, links_median, links, view_median,
               syncs, sync_median, sync_max, saves, save_median}],
     views: [{model, view, secs, times}] slowest first,
     manifests: {name: file}, addins: {name: {vendor, assembly, autodesk}}}"""
    starts = [j["startup"]["secs"] for j in journals if j["startup"]["secs"]]
    suspects = {}
    addins = {}
    mans = {}
    for j in journals:
        mans.update(j.get("manifests") or {})
        for a in j["startup"]["addins"]:
            addins[a["name"]] = a
        for s in j["startup"]["stretches"]:
            third = [n for n in s["addins"] if not (addins.get(n) or {}).get("autodesk")]
            for n in third:
                e = suspects.setdefault(n, {"name": n, "secs": 0.0, "times": 0, "longest": 0.0})
                e["times"] += 1
                e["secs"] += s["secs"] / max(1, len(third))
                e["longest"] = max(e["longest"], s["secs"])
    for e in suspects.values():
        a = addins.get(e["name"]) or {}
        e["vendor"] = a.get("vendor", "")
        e["secs"] = round(e["secs"] / max(1, len(starts)), 1)   # share per start-up
    per = {}
    views = {}
    for j in journals:
        for ev in j["events"]:
            name = ev.get("model") or "?"
            p = per.setdefault(name, {"model": name, "open": [], "links": [], "link_count": 0,
                                      "view": [], "sync": [], "save": []})
            if ev["kind"] == "open":
                p["open"].append(ev["secs"])
                if ev["links"]:
                    p["links"].append(ev["links_secs"])
                    p["link_count"] = max(p["link_count"], ev["links"])
                p["view"].append(ev["view_secs"])
            elif ev["kind"] in ("sync", "save"):
                p[ev["kind"]].append(ev["secs"])
            elif ev["kind"] == "view":
                k = (name, ev["view"])
                e = views.setdefault(k, {"model": name, "view": ev["view"], "secs": 0.0, "times": 0,
                                         "view_type": ev.get("view_type", "")})
                e["times"] += 1
                e["secs"] = max(e["secs"], ev["secs"])
    models = []
    for p in per.values():
        if not (p["open"] or p["sync"] or p["save"]):
            continue
        models.append({
            "model": p["model"], "opens": len(p["open"]), "open_median": round(_median(p["open"]), 1),
            "open_max": round(max(p["open"] or [0]), 1), "links_median": round(_median(p["links"]), 1),
            "links": p["link_count"], "view_median": round(_median(p["view"]), 1),
            "syncs": len(p["sync"]), "sync_median": round(_median(p["sync"]), 1),
            "sync_max": round(max(p["sync"] or [0]), 1), "saves": len(p["save"]),
            "save_median": round(_median(p["save"]), 1)})
    low = (model or "").lower()
    models.sort(key=lambda m: (m["model"].lower() != low, -max(m["open_max"], m["sync_max"])))
    vlist = sorted(views.values(), key=lambda v: v["secs"], reverse=True)
    return {
        "journals": len(journals),
        "startup": {"median": round(_median(starts), 1), "max": round(max(starts or [0]), 1),
                    "runs": len(starts),
                    "suspects": sorted(suspects.values(), key=lambda e: e["secs"], reverse=True)},
        "models": models, "views": vlist, "manifests": mans, "addins": addins}


# ------------------------------------------------------------- findings

def _s(secs):
    secs = float(secs)
    if secs >= 90:
        return "%d min %d s" % (secs // 60, secs % 60)
    return "%.0f s" % secs if secs >= 10 else "%.1f s" % secs


def _n(count, word):
    return "%d %s%s" % (count, word, "" if count == 1 else "s")


def can_switch_off(name):
    """pyRevit runs CrashDetector itself, so it is never offered."""
    return "pyrevit" not in (name or "").lower()


def findings(summary, model=None, warnings=None):
    """Cards for the window, slowest first: {status, title, detail, fix, actions, evidence}.
    status: slow | ok. warnings: warning count of the open model, or None."""
    out = []
    st = summary["startup"]
    if st["runs"]:
        sus = [e for e in st["suspects"] if e["secs"] >= 1][:4]
        slow = st["median"] >= SLOW["startup"]
        c = {"status": "slow" if slow else "ok", "title": "Revit start-up: %s" % _s(st["median"]),
             "detail": "Usually %s, slowest %s, over %s." % (_s(st["median"]), _s(st["max"]), _n(st["runs"], "start")),
             "fix": "", "actions": [], "evidence": [], "secs": st["median"]}
        if sus:
            longest = max(e["longest"] for e in sus)
            c["detail"] += (" The longest wait (%s) was while these add-ins started: %s. The journal "
                            "can't split that time between them." % (_s(longest), ", ".join(e["name"] for e in sus)))
            if not all(can_switch_off(e["name"]) for e in sus):
                c["detail"] += " pyRevit runs CrashDetector, so it is not offered here."
            c["fix"] = ("Switch off add-ins you don't use every day. It takes effect next time Revit "
                        "starts, and you can switch them back on here.")
            for e in sus:
                if not can_switch_off(e["name"]):
                    continue
                c["actions"].append({"id": "addin_off", "label": "Switch off %s" % e["name"], "name": e["name"]})
        out.append(c)
    low = (model or "").lower()
    for m in summary["models"]:
        mine = m["model"].lower() == low
        if m["opens"]:
            slow = m["open_median"] >= SLOW["open"]
            parts = ["Opening %s takes %s (slowest %s, %s)." % (
                m["model"], _s(m["open_median"]), _s(m["open_max"]), _n(m["opens"], "open"))]
            fix = []
            if m["links"] and m["links_median"] >= 2:
                parts.append("%s add%s %s." % (_n(m["links"], "link"), "s" if m["links"] == 1 else "",
                                                _s(m["links_median"])))
                fix.append("Unload links you don't need while you work (Manage Links), or open it with "
                           "Open Safely to see how fast it is without them.")
            if m["view_median"] >= 3:
                parts.append("Drawing the first view takes %s." % _s(m["view_median"]))
                fix.append("Make a light start view (a drafting view or a sheet with a note) and set it "
                           "as the starting view in Manage > Starting View.")
            slow = slow or m["links_median"] >= 5 or m["view_median"] >= 5
            if slow:
                fix.append("Open it with only the worksets you need (Open > Worksets: Specify), purge "
                           "unused families, and tick Compact when you next save it.")
            out.append({"status": "slow" if slow else "ok", "title": "Open %s: %s" % (m["model"], _s(m["open_median"])),
                        "detail": " ".join(parts), "fix": " ".join(fix), "actions": [], "evidence": [],
                        "secs": m["open_median"] + (1000 if mine else 0)})
        if m["syncs"]:
            slow = m["sync_median"] >= SLOW["sync"]
            out.append({"status": "slow" if slow else "ok",
                        "title": "Sync %s: %s" % (m["model"], _s(m["sync_median"])),
                        "detail": "Sync with Central takes %s (slowest %s, %s)." % (
                            _s(m["sync_median"]), _s(m["sync_max"]), _n(m["syncs"], "sync")),
                        "fix": ("Sync more often so each sync carries less, relinquish what you don't need, "
                                "and ask the model owner to Compact Central now and then.") if slow else "",
                        "actions": [], "evidence": [], "secs": m["sync_median"] + (1000 if mine else 0)})
        if m["saves"] and m["save_median"] >= SLOW["save"]:
            out.append({"status": "slow", "title": "Save %s: %s" % (m["model"], _s(m["save_median"])),
                        "detail": "Saving takes %s (%s)." % (_s(m["save_median"]), _n(m["saves"], "save")),
                        "fix": "Tick Compact File in Save As > Options once, and purge unused families.",
                        "actions": [], "evidence": [], "secs": m["save_median"] + (1000 if mine else 0)})
    slow_views = [v for v in summary["views"] if v["secs"] >= SLOW["view"]][:5]
    if slow_views:
        c = {"status": "slow", "title": "Slowest views to open", "detail": "", "secs": slow_views[0]["secs"],
             "fix": ("Lower the detail level, turn off shadows and ambient occlusion, tighten the crop "
                     "region and view range, and hide linked models you don't need in these views."),
             "actions": [], "evidence": [("%s" % _s(v["secs"]), "%s (%s)" % (v["view"], v["model"]))
                                         for v in slow_views]}
        c["detail"] = "%s took %s to open the first time." % (slow_views[0]["view"], _s(slow_views[0]["secs"]))
        for v in slow_views:
            if v["model"].lower() == low:
                c["actions"].append({"id": "open_view", "label": "Open %s" % v["view"], "view": v["view"]})
        out.append(c)
    if warnings is not None and model:
        slow = warnings >= 500
        out.append({"status": "slow" if slow else "ok", "title": "Warnings in %s: %d" % (model, warnings),
                    "detail": "Every warning is checked again when Revit regenerates, so many warnings "
                              "slow down editing and syncing." if slow else "A healthy number.",
                    "fix": "Fix the duplicates and overlaps first (Manage > Warnings)." if slow else "",
                    "actions": [], "evidence": [], "secs": warnings / 50.0})
    out.sort(key=lambda c: (c["status"] != "slow", -c.get("secs", 0)))
    return out


def addins_off_card(entries):
    """Add-ins CrashDetector switched off, with a way back."""
    if not entries:
        return None
    names = ", ".join(e["name"] for e in entries)
    return {"status": "ok", "title": "Switched off here: %s" % names,
            "detail": "These start again when you switch them back on and restart Revit. The files "
                      "are kept in %LOCALAPPDATA%\\CrashDetector\\disabled-addins.",
            "fix": "", "evidence": [], "secs": 0,
            "actions": [{"id": "addin_on", "label": "Switch %s back on" % e["name"], "to": e["to"]}
                        for e in entries]}


def cache_card(stale, old, human, days, backup_days):
    """Old cloud model copies and old backups. human(bytes) -> text."""
    if not stale and not old:
        return None
    acts = []
    parts = []
    if stale:
        size = sum(e["size"] for e in stale)
        parts.append("%s not opened for %d days or more take %s: %s." % (
            "1 cloud model copy" if len(stale) == 1 else "%d cloud model copies" % len(stale),
            days, human(size), ", ".join(e["name"] for e in stale[:6]) + (" and more" if len(stale) > 6 else "")))
        acts.append({"id": "caches_aside", "label": "Move %s aside" % ("1 copy" if len(stale) == 1 else "%d copies" % len(stale))})
    if old:
        size = sum(e.get("size", 0) for e in old)
        parts.append("%s from earlier resets %s older than %d days (%s)." % (
            _n(len(old), "backup"), "is" if len(old) == 1 else "are", backup_days, human(size)))
        acts.append({"id": "backups_empty", "label": "Empty old backups (%s)" % human(size)})
    return {"status": "ok", "title": "Old cloud model copies", "detail": " ".join(parts) + " " + (
            "Moving them aside is safe: Revit downloads a fresh copy next time you open the model. "
                    "Changes you never synced stay in the backup for %d days. Only Empty old backups "
                    "deletes, and only CrashDetector's own backups." % backup_days),
            "fix": "", "actions": acts, "evidence": [], "secs": 0}


def result(cards, model, journals):
    """What the window shows: {headline, headline_grey, status, model, checks, label, footer}."""
    slow = [c for c in cards if c["status"] == "slow"]
    checks = [dict(c, status="warn" if c["status"] == "slow" else "ok",
                   pill="Slow" if c["status"] == "slow" else "Fine") for c in cards]
    if slow:
        head = "%s slowing you down." % (_n(len(slow), "thing") + (" is" if len(slow) == 1 else " are"))
        grey = "Slowest first, with what to try."
    elif cards:
        head, grey = "Nothing stands out.", "Revit is about as quick as it gets here."
    else:
        head, grey = "No timings yet.", "Open, save or sync a model and run this again."
    return {"headline": head, "headline_grey": grey, "status": "warn" if slow else "ok",
            "host_note": "Could be quicker" if slow else "Quick",
            "model": model or "", "checks": checks, "label": "Speed check over %s" % _n(journals, "journal"),
            "footer": ("Every number comes from the timings Revit writes into your own journals "
                       "(recent ones only); nothing is sent anywhere. Times include your PC and network, "
                       "so the same model can be faster on another machine.")}
