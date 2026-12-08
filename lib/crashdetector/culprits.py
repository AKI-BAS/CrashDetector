# -*- coding: utf-8 -*-
"""Repeat culprits: the elements, views, links and add-ins that keep showing
up when Revit fails, counted over all the journals CrashDetector has read.

PURE module: runs in pyRevit's IronPython 2.7 and in CPython 3 (tests).

A "System exception ... for element N of class C in dbview V" line names the
element Revit was handling and the view it was drawing. Element ids belong
to one model, so every culprit is kept per model name.
"""
from __future__ import print_function

import re

from crashdetector import report

RE_ELEMENT = re.compile(
    r"System exception in (?P<func>\w+)"
    r"(?:\s+for element (?P<element>\d+) of class (?P<cls>\w+))?"
    r"(?:\s+in dbview (?P<view>\d+) of class (?P<vcls>\w+))?")

# Revit's internal class names, in words people use.
CLASS_WORDS = {
    "RvtLinkInstance": "linked model", "LinearDimString": "dimension",
    "DBViewPlan": "plan view", "DBViewSection": "section view", "DBView3D": "3D view",
    "DBViewSheet": "sheet", "DBViewDrafting": "drafting view", "DBViewElevation": "elevation",
    "ImportInstance": "imported CAD", "FamilyInstance": "family instance",
    "TextNote": "text note", "Room": "room", "Wall": "wall", "Floor": "floor",
}


def words(cls):
    return CLASS_WORDS.get(cls or "", cls or "item")


def failed(session):
    return session.get("exit") in ("crash", "unknown", "killed") or bool(session.get("open_failures"))


def from_session(session, verdict=None):
    """Culprits named in one session: [{kind, key, ...}].

    kind: element | view | link_cache | addin."""
    model = report.main_model_name(session)
    out = []
    seen = set()

    def add(item):
        if item["key"] not in seen:
            seen.add(item["key"])
            out.append(item)

    for e in session.get("events", []):
        if e.get("kind") != "error" or "System exception" not in (e.get("text") or ""):
            continue
        m = RE_ELEMENT.search(e["text"])
        if not m:
            continue
        base = {"model": model, "t": e.get("t"), "line": e.get("line"), "func": m.group("func"),
                "text": e["text"]}
        el = int(m.group("element")) if m.group("element") else None
        vw = int(m.group("view")) if m.group("view") else None
        if el is not None:
            add(dict(base, kind="element", key="element:%s:%s" % (model, el), id=el, cls=m.group("cls"),
                     view_ids=[vw] if vw is not None else [], view_cls=m.group("vcls")))
        if vw is not None:
            add(dict(base, kind="view", key="view:%s:%s" % (model, vw), id=vw, cls=m.group("vcls"),
                     element_ids=[el] if el is not None else [],
                     element_cls=[m.group("cls")] if el is not None else []))
        elif el is None:
            continue
    for f in session.get("open_failures") or []:
        if f.get("suspect_is_link") and f.get("suspect"):
            add({"kind": "link_cache", "key": "link_cache:%s" % (f.get("suspect_guid") or f["suspect"]),
                 "model": f.get("requested") or model, "name": f["suspect"],
                 "guid": f.get("suspect_guid") or "", "t": f.get("t"), "line": f.get("line"),
                 "text": f.get("message") or ""})
    if verdict and verdict.get("category") == "addin" and verdict.get("addin"):
        add({"kind": "addin", "key": "addin:%s" % verdict["addin"], "model": model,
             "name": verdict["addin"], "t": verdict.get("crash_time") or session.get("end"),
             "line": None, "text": verdict.get("cause") or ""})
    return out


def tally(rows):
    """Count culprits over rows ({"session", "verdict"}), most frequent first.

    Each entry: the culprit fields plus count (sessions it appeared in),
    failures (of those, sessions that crashed or failed to open), last (time),
    sessions (journal ids) and lines ([(journal id, line, text)])."""
    found = {}
    for r in rows:
        s = r["session"]
        for c in from_session(s, r.get("verdict")):
            e = found.get(c["key"])
            if e is None:
                e = dict(c, count=0, failures=0, last="", sessions=[], lines=[])
                for k in ("view_ids", "element_ids", "element_cls"):
                    if k in c:
                        e[k] = list(c[k])
                found[c["key"]] = e
            else:                               # the same view with other items, and so on
                for k in ("view_ids", "element_ids"):
                    for v in c.get(k) or []:
                        if v not in e[k]:
                            e[k].append(v)
                            if k == "element_ids":
                                e["element_cls"].append(c["element_cls"][c[k].index(v)])
            e["count"] += 1
            if failed(s):
                e["failures"] += 1
            if (c.get("t") or "") > e["last"]:
                e["last"] = c.get("t") or ""
            e["sessions"].append(s.get("id", ""))
            if c.get("line"):
                e["lines"].append((s.get("id", ""), c["line"], c.get("text", "")))
    out = sorted(found.values(), key=lambda e: (e["lines"][0][1] if e["lines"] else 0))
    return sorted(out, key=lambda e: (e["failures"], e["count"]), reverse=True)


def for_model(entries, model_name):
    """Culprits that belong to this model (case-insensitive name match).
    Add-ins and link caches count for every model they were seen with."""
    name = (model_name or "").lower()
    return [e for e in entries if (e.get("model") or "").lower() == name]


def describe(entry):
    """One line a person can read."""
    times = "%d time%s" % (entry["count"], "" if entry["count"] == 1 else "s")
    if entry["kind"] == "element":
        return "%s %d was being handled when Revit failed (%s)." % (
            words(entry["cls"]).capitalize(), entry["id"], times)
    if entry["kind"] == "view":
        return "Revit failed while drawing %s %d (%s)." % (words(entry["cls"]), entry["id"], times)
    if entry["kind"] == "link_cache":
        return "The local copy of the link %s failed to load (%s)." % (entry["name"], times)
    return "The add-in %s was involved in a crash (%s)." % (entry["name"], times)
