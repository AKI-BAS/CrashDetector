# -*- coding: utf-8 -*-
"""Pre-flight check: before you work, look at the open model and this PC for
the things that made Revit fail before.

PURE module: runs in pyRevit's IronPython 2.7 and in CPython 3 (tests).
The button script collects the facts from Revit and Windows; this module
only judges them. It lowers the risk of a crash, it does not prevent one.

facts = {
  "model": "Model.rvt", "model_guid": "...",          # guid only for cloud models
  "ram": {"free_mb": 0, "total_mb": 0},               # or None
  "warnings": 0,                                      # or None
  "links": [{"name": "Link.rvt", "guid": "..."}],     # links in the open model
  "addins": ["Add-in name", ...],                     # add-ins running now
  "lookup": callable(id) -> (exists, label),          # element or view in the open model
}
"""
from __future__ import print_function

from crashdetector import culprits, view

RISK, WARN, OK = "risk", "warn", "ok"
ORDER = {RISK: 0, WARN: 1, OK: 2}

RAM_RISK_MB, RAM_WARN_MB = 2048, 4096
WARNINGS_RISK, WARNINGS_WARN = 2000, 500
MAX_ITEMS = 5


def _check(id_, status, title, detail, fix="", evidence=None, actions=None):
    return {"id": id_, "status": status, "title": title, "detail": detail, "fix": fix,
            "evidence": evidence or [], "actions": actions or []}


def check_memory(facts, rows):
    ram = facts.get("ram")
    past = [r for r in rows if (r.get("verdict") or {}).get("category") == "memory"]
    note = ""
    if past:
        note = " Revit crashed from low memory %d time%s on this PC before." % (
            len(past), "" if len(past) == 1 else "s")
    if not ram or not ram.get("total_mb"):
        return _check("memory", WARN if past else OK, "Memory",
                      "Could not read free memory." + note)
    free, total = ram["free_mb"], ram["total_mb"]
    pct = 100.0 * free / total
    detail = "%.1f GB free of %.0f GB (%d%%).%s" % (free / 1024.0, total / 1024.0, pct, note)
    ev = [("", r["verdict"]["cause"]) for r in past[:2]]
    if free < RAM_RISK_MB or pct < 10:
        return _check("memory", RISK, "Memory is almost full", detail,
                      "Close other models and programs, and unload links you don't need, "
                      "before you start.", ev)
    if free < RAM_WARN_MB or pct < 20:
        return _check("memory", WARN, "Memory is getting low", detail,
                      "Close what you don't need. Big views and 3D views use the most.", ev)
    return _check("memory", OK, "Memory", detail)


def check_culprits(facts, entries):
    mine = [e for e in culprits.for_model(entries, facts.get("model"))
            if e["kind"] in ("element", "view")]
    if not mine:
        return _check("culprits", OK, "Items that crashed Revit before",
                      "Nothing in this model was named in a past crash.")
    lookup = facts.get("lookup")

    def look(n):
        if not lookup:
            return True, ""
        try:
            return lookup(n)
        except Exception:   # noqa: BLE001 - a failed lookup just means "unknown"
            return True, ""

    def named(cls, n, label):
        return "%s %d%s" % (culprits.words(cls), n, (" (%s)" % label) if label else "")

    items, actions, ev, live = [], [], [], 0
    for e in mine[:MAX_ITEMS]:
        exists, label = look(e["id"])
        text = culprits.describe(e)
        if label:
            text = text.replace(" %d " % e["id"], " %d (%s) " % (e["id"], label), 1)
        if not exists:
            text += " It is no longer in the model."
        else:
            live += 1
            if e["kind"] == "element":
                views = [v for v in e.get("view_ids") or [] if look(v)[0]]
                covered = [x for x in mine[:MAX_ITEMS] if x["kind"] == "view" and x["id"] in views
                           and e["id"] in (x.get("element_ids") or [])]
                if covered:
                    pass                        # the view's button opens it and selects this item
                elif views:
                    actions.append({"id": "show_in_view", "label": "Show %s %d" % (culprits.words(e["cls"]), e["id"]),
                                    "view_id": views[0], "element_ids": [e["id"]]})
                else:
                    actions.append({"id": "select", "label": "Select %s %d" % (culprits.words(e["cls"]), e["id"]),
                                    "element_id": e["id"]})
            else:
                shown = []
                for n, cls in zip(e.get("element_ids") or [], e.get("element_cls") or []):
                    ok, lab = look(n)
                    if ok:
                        shown.append(n)
                        text += " While drawing it, Revit was handling %s." % named(cls, n, lab)
                actions.append({"id": "show_in_view",
                                "label": ("Open %s %d and select the item%s" % (
                                    culprits.words(e["cls"]), e["id"], "s" if len(shown) > 1 else ""))
                                if shown else "Open %s %d" % (culprits.words(e["cls"]), e["id"]),
                                "view_id": e["id"], "element_ids": shown})
        items.append(text)
        for sid, line, txt in e["lines"][:1]:
            ev.append(("%s line %d" % (sid, line), view.clean_line(txt)))
    if not live:
        return _check("culprits", OK, "Items that crashed Revit before",
                      " ".join(items), evidence=ev)
    worst = max(e["failures"] for e in mine[:MAX_ITEMS])
    return _check("culprits", RISK if worst >= 2 else WARN,
                  "%d item%s in this model crashed Revit before" % (live, "" if live == 1 else "s"),
                  " ".join(items),
                  "Avoid opening those views, or hide or unload the item first. If it is a "
                  "linked model or imported CAD, reload or replace it.", ev, actions)


def check_links(facts, cloud_models):
    links = facts.get("links") or []
    if not links:
        return _check("links", OK, "Linked models", "No Revit links in this model.")
    by_guid = dict((m["model_guid"].lower(), m) for m in cloud_models if m.get("model_guid"))
    by_name = dict((m["name"].lower(), m) for m in cloud_models if m.get("name"))
    bad = []
    for ln in links:
        m = by_guid.get((ln.get("guid") or "").lower()) or by_name.get((ln.get("name") or "").lower())
        if m and m.get("corrupt_seen"):
            bad.append((ln, m))
    if not bad:
        return _check("links", OK, "Linked models",
                      "%d link%s. None failed to load on this PC before." % (
                          len(links), "" if len(links) == 1 else "s"))
    actions = [{"id": "reset", "label": "Reset local copy of %s" % m["name"],
                "target_guid": m["model_guid"]} for _, m in bad]
    detail = " ".join("The local copy of %s failed to load on %s." % (
        m["name"], view.nice_time(m["corrupt_seen"])) for _, m in bad)
    return _check("links", RISK,
                  "%d link%s with a damaged copy on this PC" % (len(bad), "" if len(bad) == 1 else "s"),
                  detail, "Close the model, reset the link's local copy, then open it again.",
                  actions=actions)


def check_addins(facts, entries):
    loaded = set(a.lower() for a in facts.get("addins") or [])
    hits = [e for e in entries if e["kind"] == "addin" and e["name"].lower() in loaded]
    if not hits:
        return _check("addins", OK, "Add-ins", "No add-in running now was involved in a past crash.")
    return _check("addins", WARN,
                  "%d add-in%s running now crashed Revit before" % (len(hits), "" if len(hits) == 1 else "s"),
                  " ".join(culprits.describe(e) for e in hits),
                  "Update the add-in, or turn it off in its own settings if you don't need it today.")


def check_history(facts, rows):
    name = (facts.get("model") or "").lower()
    bad = [r for r in rows if culprits.failed(r["session"]) and
           view.model_name(r["session"]).lower() == name and r["session"].get("exit") != "running"]
    if len(bad) < 2:
        return _check("history", OK, "Crash history",
                      "This model failed %s in your recent journals." % ("once" if bad else "never"))
    last = max((r["session"].get("end") or r["session"].get("start") or "") for r in bad)
    cats = sorted(set(view.CATEGORY_LINE.get((r.get("verdict") or {}).get("category"), "").rstrip(".")
                      for r in bad) - set([""]))
    return _check("history", WARN if len(bad) < 4 else RISK,
                  "This model failed %d times recently" % len(bad),
                  "Last time %s.%s" % (view.nice_time(last),
                                       (" Causes: " + "; ".join(cats) + ".") if cats else ""),
                  "Sync and save more often today, and open the Crash Report for the details.",
                  [(r["session"].get("id", ""), view.headline(r["session"], r.get("verdict"))[0])
                   for r in bad[:3]])


def check_warnings(facts):
    n = facts.get("warnings")
    if n is None:
        return _check("warnings", OK, "Model warnings", "Could not count the warnings.")
    if n >= WARNINGS_RISK:
        st = RISK
    elif n >= WARNINGS_WARN:
        st = WARN
    else:
        return _check("warnings", OK, "Model warnings", "%d warnings. That is fine." % n)
    return _check("warnings", st, "%d warnings in this model" % n,
                  "Many warnings make a model slow and are often found in models that crash.",
                  "Fix the duplicate and overlapping ones first (Manage > Warnings).")


def run(facts, rows, cloud_models):
    entries = culprits.tally(rows)
    checks = [check_memory(facts, rows), check_culprits(facts, entries),
              check_links(facts, cloud_models), check_addins(facts, entries),
              check_history(facts, rows), check_warnings(facts)]
    checks.sort(key=lambda c: ORDER[c["status"]])
    risks = len([c for c in checks if c["status"] == RISK])
    warns = len([c for c in checks if c["status"] == WARN])
    name = facts.get("model") or "This session"
    if risks:
        head = "%s: %d thing%s to fix first." % (name, risks, "" if risks == 1 else "s")
    elif warns:
        head = "%s: %d thing%s to keep an eye on." % (name, warns, "" if warns == 1 else "s")
    else:
        head = "%s looks ready." % name
    return {"headline": head, "model": facts.get("model") or "",
            "headline_grey": "Checked memory, past crashes, links, add-ins and warnings.",
            "status": RISK if risks else (WARN if warns else OK),
            "checks": checks}
