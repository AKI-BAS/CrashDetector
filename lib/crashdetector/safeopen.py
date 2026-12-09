# -*- coding: utf-8 -*-
"""Open safely: choose a model that keeps crashing and decide how to open it
with as little as possible loaded.

PURE module: runs in pyRevit's IronPython 2.7 and in CPython 3 (tests).
The Revit side (copy, unload links on the copy, open) is in safeflow.py.

A model on disk or on a server drive is copied first, and only the copy is
touched: links are switched off in the copy and the copy opens detached.
A cloud model opens straight from the cloud, detached, so nothing goes back
to the cloud. Closing all worksets keeps most of the model and links on their
own worksets from loading. The original model is never changed.
"""
from __future__ import print_function

import os
import re

from crashdetector import cloudcache, report

SAFE_TAG = "_SAFE_"
KEEP_COPIES = 3
RE_COPY = re.compile(r"_SAFE_\d{8}-\d{4}(?:-\d+)?\.rvt$", re.I)
# Problems where an audit is worth the extra minutes.
AUDIT_FOR = ("corruption", "model_health")
PROBLEM_WORDS = {
    "addin": "an add-in", "corruption": "damaged model data", "graphics": "graphics",
    "memory": "low memory", "model_health": "model health", "sync": "sync",
    "random": "no clear cause", "unknown": "no clear cause",
}


def _norm(path):
    return (path or "").replace("/", "\\").lower()


def _base(path):
    return re.split(r"[\\/]", path or "")[-1]


def _key(kind, path, guid):
    return "cloud:" + guid if kind == "cloud" else "file:" + _norm(path)


def _kind(path):
    if cloudcache.parse_cloud_path(path):
        return "cloud"
    low = (path or "").lower()
    if low.startswith("rsn:") or low.startswith("cld:"):
        return "server"
    if re.match(r"^([a-z]:\\|\\\\)", low):
        return "file"
    return ""


def candidates(rows, open_paths=(), exists=os.path.exists):
    """Models worth opening safely, newest first, one entry per model.

    rows: from report.build_rows (newest first). open_paths: paths or cloud
    model guids of models open right now (lower case).
    Each: {key, name, kind (file|cloud|server), path, region, project_guid,
    model_guid, last_seen, problems, last_problem, open_failed, exists,
    is_open, workshared}."""
    found = {}
    order = []
    open_set = set(_norm(p) for p in open_paths)

    def add(name, path, kind, when, verdict, failed, cloud=None, workshared=False):
        guid = (cloud or {}).get("model_guid", "")
        key = _key(kind, path, guid)
        c = found.get(key)
        if c is None:
            c = {"key": key, "name": name, "kind": kind, "path": path or "",
                 "region": (cloud or {}).get("region", ""),
                 "project_guid": (cloud or {}).get("project_guid", ""), "model_guid": guid,
                 "last_seen": when, "problems": 0, "last_problem": "", "open_failed": False,
                 "exists": kind == "cloud" or (kind == "file" and bool(exists(path))),
                 "is_open": (guid in open_set) if kind == "cloud" else _norm(path) in open_set,
                 "workshared": workshared}
            found[key] = c
            order.append(key)
        if not c["path"] and path:
            c["path"] = path
        if not c["region"] and cloud and cloud.get("region"):
            c["region"] = cloud["region"]
        if workshared:
            c["workshared"] = True
        if verdict is not None or failed:
            c["problems"] += 1
            if not c["last_problem"]:
                c["last_problem"] = (verdict or {}).get("category") or ("corruption" if failed else "unknown")
        if failed:
            c["open_failed"] = True
        return c

    for r in rows:
        s = r["session"]
        when = s.get("end") or s.get("start") or ""
        v = r.get("verdict")
        crashed = s.get("exit") in ("crash", "unknown", "killed")
        for m in s.get("models", []):
            if m.get("link"):
                continue
            path = m.get("path") or ""
            kind = _kind(path)
            if not kind:
                continue
            add(m.get("name") or _base(path), path, kind, when,
                v if crashed else None, False, cloudcache.parse_cloud_path(path),
                bool(m.get("workshared")))
        for f in s.get("open_failures") or []:
            g = (f.get("requested_guid") or "").lower()
            if not g:
                continue
            cm = (s.get("cloud_models") or {}).get(g, {})
            info = cloudcache.parse_cloud_path(cm.get("path")) or {
                "model_guid": g, "project_guid": cm.get("project_guid", ""), "region": ""}
            add(f.get("requested") or cm.get("name") or "model", cm.get("path", ""), "cloud", when,
                v, True, info, True)
    return [found[k] for k in order]


def default_options(c):
    """What to switch off, by what went wrong with this model before."""
    return {
        "close_worksets": True,
        "unload_links": c.get("kind") != "cloud",
        "audit": bool(c.get("open_failed")) or c.get("last_problem") in AUDIT_FOR,
    }


def safe_name(name):
    base = _base(name or "model")
    if base.lower().endswith(".rvt"):
        base = base[:-4]
    return re.sub(r'[\\/:*?"<>|]+', "_", base).strip() or "model"


def copy_path(folder, name, now, exists=os.path.exists):
    """<folder>\\<Model>_SAFE_<yyyymmdd-HHMM>.rvt, never an existing file.
    now: '2026-12-09T10:15:00'."""
    stamp = now[0:4] + now[5:7] + now[8:10] + "-" + now[11:13] + now[14:16]
    base = os.path.join(folder, safe_name(name) + SAFE_TAG + stamp)
    path = base + ".rvt"
    n = 2
    while exists(path):
        path = "%s-%d.rvt" % (base, n)
        n += 1
    return path


def copy_folder(documents):
    return os.path.join(documents, "CrashDetector Safe Copies")


def cleanup_plan(files, keep=KEEP_COPIES):
    """Old safe copies to remove: [(path, mtime)] -> paths. Only files named
    <Model>_SAFE_<stamp>.rvt count; the newest `keep` stay."""
    ours = [(p, t) for p, t in files if RE_COPY.search(_base(p))]
    ours.sort(key=lambda x: x[1], reverse=True)
    return [p for p, _ in ours[keep:]]


def card(c):
    """List entry: {title, sub, badge}."""
    where = {"cloud": "Cloud model", "file": "File", "server": "Revit Server"}.get(c["kind"], "")
    parts = [where]
    if c.get("last_seen"):
        from crashdetector import view
        parts.append("last used " + view.short_date(c["last_seen"]))
    if c.get("problems"):
        parts.append("%d problem%s" % (c["problems"], "" if c["problems"] == 1 else "s"))
    badge = ""
    if c.get("is_open"):
        badge = "OPEN NOW"
    elif c.get("open_failed"):
        badge = "WOULD NOT OPEN"
    elif c.get("problems"):
        badge = "CRASHED"
    return {"title": c["name"], "sub": ", ".join(p for p in parts if p), "badge": badge}


def blocker(c):
    """Why this model can't be opened safely from here, or ''."""
    if c["kind"] == "server":
        return "Revit Server models can't be opened safely from here yet. Open it with Detach and worksets closed in Revit's Open dialog."
    if c.get("is_open"):
        return "%s is open right now. Close it first, then open it safely." % c["name"]
    if c["kind"] == "file" and not c.get("exists"):
        return "The file is not there any more:\n%s" % c["path"]
    if c["kind"] == "cloud" and not c.get("model_guid"):
        return "The journal does not say which cloud model this is."
    return ""


def steps(c, opts):
    """What will happen, in order, as plain sentences."""
    out = []
    if c["kind"] == "cloud":
        out.append("Opens %s from the cloud, detached. Nothing you do in it goes back to the "
                   "cloud model or reaches the rest of the team." % c["name"])
    else:
        out.append("Copies %s to the CrashDetector Safe Copies folder in your Documents. "
                   "Your model is not touched." % c["name"])
        if opts.get("unload_links"):
            out.append("Switches the Revit links off in the copy, so none of them load.")
        if c.get("workshared"):
            out.append("Opens the copy detached, so it can't sync to the central model.")
        else:
            out.append("Opens the copy.")
    if opts.get("close_worksets"):
        out.append("All worksets start closed: only what sits on no workset loads. Open the ones "
                   "you need in Manage Worksets, one at a time, to find the one that crashes.")
    if opts.get("audit"):
        out.append("Audits the model while it opens. This finds and fixes damaged data, and takes "
                   "longer.")
    return out


def why(c):
    """One line on why this model is in the list."""
    if c.get("open_failed"):
        return "Revit could not open it last time."
    if c.get("problems"):
        word = PROBLEM_WORDS.get(c.get("last_problem"), "no clear cause")
        return "Revit stopped with it open %d time%s recently. Last cause: %s." % (
            c["problems"], "" if c["problems"] == 1 else "s", word)
    return "Opened recently with no problems found."


def browse_candidate(path):
    """A candidate for a file the user picked by hand."""
    return {"key": _key("file", path, ""), "name": _base(path), "kind": "file",
            "path": path, "region": "", "project_guid": "", "model_guid": "", "last_seen": "",
            "problems": 0, "last_problem": "", "open_failed": False, "exists": True,
            "is_open": False, "workshared": False}


def model_for_session(session, cands):
    """The candidate for a crash report row's model, or None."""
    name = report.main_model_name(session).lower()
    for c in cands:
        if c["name"].lower() == name:
            return c
    return None
