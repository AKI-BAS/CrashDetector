# -*- coding: utf-8 -*-
"""What the CrashDetector windows show, as plain data.

PURE module: runs in pyRevit's IronPython 2.7 and in CPython 3 (tests).
The WPF windows (crashdetector.ui) only put these strings on screen, so all
wording and choices are tested here.
"""
from __future__ import print_function

import re

from crashdetector import report

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

RE_PREFIX = re.compile(r"^\s*[A-Z]?\s*\d{2}-\w{3}-\d{4} \d\d:\d\d:\d\d\.\d+;\s*(\d+:<\s*)?")

# Grey second half of the headline, per crash category.
CATEGORY_LINE = {
    "addin": "An add-in failed.",
    "startup": "Revit failed to start.",
    "graphics": "Revit failed while drawing a view.",
    "memory": "The computer ran out of memory.",
    "corruption": "Model data looks damaged.",
    "sync": "A sync or network step failed.",
    "model_health": "The model needs a health check.",
    "random": "No clear cause in the journal.",
    "unknown": "No clear cause in the journal.",
}

STATUS = {
    # exit label -> (text on the pill, kind used for colour)
    "CRASH": ("Crash", "bad"),
    "OPEN FAILED": ("Open failed", "bad"),
    "killed": ("Closed by force", "bad"),
    "unknown": ("Ended early", "warn"),
    "clean": ("Closed normally", "ok"),
    "running": ("Running now", "ok"),
}


# ------------------------------------------------------------- small helpers

def nice_time(iso, with_date=True):
    """'2026-12-07T15:38:20' -> '7 Dec 2026 at 15:38' (or '15:38:20')."""
    if not iso or len(iso) < 16:
        return "?"
    if not with_date:
        return iso[11:19]
    try:
        y, m, d = int(iso[0:4]), int(iso[5:7]), int(iso[8:10])
        return "%d %s %d at %s" % (d, MONTHS[m - 1], y, iso[11:16])
    except (ValueError, IndexError):
        return iso.replace("T", " ")


def short_date(iso):
    if not iso or len(iso) < 16:
        return "?"
    try:
        return "%d %s, %s" % (int(iso[8:10]), MONTHS[int(iso[5:7]) - 1], iso[11:16])
    except (ValueError, IndexError):
        return iso[:16].replace("T", " ")


def clean_line(text):
    """Drop the journal's timestamp prefix so the evidence reads better."""
    return RE_PREFIX.sub("", text or "").strip()


def sentences(text):
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z])", (text or "").strip())
    return [p.strip() for p in parts if p.strip()]


def _failure(session):
    fails = session.get("open_failures") or []
    return fails[-1] if fails else None


def model_name(session):
    return report.main_model_name(session)


def status(session):
    label = report.exit_label(session)
    return STATUS.get(label, (label or "?", "warn"))


# ------------------------------------------------------------- list cards

def card(row):
    """One entry in the session list."""
    s = row["session"]
    text, kind = status(s)
    when = s.get("end") or s.get("start")
    return {
        "title": ("Revit %s did not start" % (s.get("revit_version") or "")
                  if (row.get("verdict") or {}).get("category") == "startup"
                  else model_name(s) or "No model was open"),
        "when": short_date(when),
        "status": text,
        "kind": kind,
        "sub": "Revit %s, %s" % (s.get("revit_version") or "?", s.get("id", "")),
    }


# ------------------------------------------------------------- detail page

def headline(session, verdict):
    """(black part, grey part) of the big headline."""
    name = model_name(session)
    fail = _failure(session)
    exit_ = session.get("exit")
    if fail:
        who = fail.get("requested") or name or "The model"
        if fail.get("suspect_is_link") and fail.get("suspect"):
            return "%s would not open." % who, "The link is damaged, not your model."
        return "%s would not open." % who, "Revit says some of its data is damaged."
    grey = CATEGORY_LINE.get((verdict or {}).get("category"), "No clear cause in the journal.")
    if (verdict or {}).get("category") == "startup":
        return "Revit %s would not start." % (session.get("revit_version") or ""), "It is not your model."
    if exit_ == "crash":
        return ("%s crashed." % name if name else "Revit crashed."), grey
    if exit_ == "killed":
        return "Revit was closed by force.", "Task Manager, a restart or a freeze."
    if exit_ == "unknown":
        return "The journal stops early.", grey
    if exit_ == "running":
        return "This session is still running.", "Nothing to check yet."
    return ("%s closed normally." % name if name else "Revit closed normally."), \
        "Nothing to fix in this session."


def art(session, verdict):
    """Which drawing to show and its two labels.

    twin: your model (ink) next to the damaged link (blue).
    broken: one tower dissolving. ok: one solid tower."""
    fail = _failure(session)
    name = model_name(session) or "No model was open"
    if fail and fail.get("suspect_is_link") and fail.get("suspect"):
        return {"kind": "twin",
                "host": fail.get("requested") or name, "host_note": "Your model. Fine on ACC.",
                "link": "%s (link)" % fail["suspect"], "link_note": "Damaged copy on this PC"}
    if fail:
        return {"kind": "broken", "host": fail.get("requested") or name,
                "host_note": "Damaged copy on this PC"}
    if (verdict or {}).get("category") == "startup":
        return {"kind": "broken", "host": "Revit %s" % (session.get("revit_version") or ""),
                "host_note": "Stopped while starting"}
    if session.get("exit") in ("crash", "killed", "unknown"):
        return {"kind": "broken", "host": name, "host_note": "Stopped here"}
    return {"kind": "ok", "host": name, "host_note": "Closed normally"}


def timeline(session, verdict, limit=6):
    """[(hh:mm:ss, text)] for 'What happened'. Short and in time order."""
    out = []
    if session.get("start"):
        out.append((session["start"], "Revit %s %s." % (
            session.get("revit_version") or "",
            "started" if session.get("started", True) else "began starting")))
    opened = []
    for e in session.get("events", []):
        if e.get("kind") == "open" and (e.get("text") or "").startswith("done:"):
            nm = e["text"].split()[-1]
            if nm not in opened:
                opened.append(nm)
                if len(opened) <= 2:
                    out.append((e["t"], "%s opened." % nm))
    syncs = [e for e in session.get("events", [])
             if e.get("kind") == "sync" and "SyncWithCentral" in (e.get("text") or "")]
    if syncs:
        out.append((syncs[-1]["t"], "Last sync with central."))
    fail = _failure(session)
    if fail:
        for ev in fail.get("evidence", []):
            if "recreated" in ev.get("text", ""):
                out.append((fail["t"], "Revit rebuilt the link %s from pieces on this PC." %
                            (fail.get("suspect") or "")))
                break
        out.append((fail["t"], "Damaged data found. The open stops, Revit keeps running."))
    if verdict and verdict.get("crash_time") and session.get("exit") != "clean":
        out.append((verdict["crash_time"], "Revit stopped."))
    out.sort(key=lambda x: x[0] or "")
    if len(out) > limit:
        out = out[:2] + out[-(limit - 2):]
    return [(nice_time(t, with_date=False), text) for t, text in out]


def actions(session, verdict):
    """Buttons for 'Do it now'. The first one is the main action."""
    acts = []
    fail = _failure(session)
    if fail:
        target = fail.get("suspect") if fail.get("suspect_is_link") else fail.get("requested")
        acts.append({"id": "reset", "label": "Reset local copy of %s" % (target or "the model"),
                     "target_guid": fail.get("suspect_guid") if fail.get("suspect_is_link")
                     else fail.get("requested_guid")})
    if (verdict or {}).get("category") == "startup":
        acts.append({"id": "startup_doctor", "label": "Run Startup Doctor for Revit %s" % (
            session.get("revit_version") or "")})
    elif session.get("exit") in ("crash", "unknown", "killed") or fail:
        from crashdetector import report
        model = report.main_model_name(session)
        if model:
            acts.append({"id": "open_safely", "label": "Open %s safely" % model})
    if session.get("journal_path"):
        acts.append({"id": "journal", "label": "Open the journal"})
        acts.append({"id": "folder", "label": "Show the journal folder"})
    acts.append({"id": "copy", "label": "Copy this report"})
    return acts


def detail(row):
    """Everything the right side of the Crash Report shows for one row."""
    s, v = row["session"], row["verdict"]
    black, grey = headline(s, v)
    build = s.get("revit_build")
    d = {
        "meta": "%s, Revit %s%s, %s" % (
            s.get("id", "?"), s.get("revit_version") or "?",
            (" (%s)" % build) if build else "", nice_time(s.get("end") or s.get("start"))),
        "headline": black,
        "headline_grey": grey,
        "art": art(s, v),
        "happened": timeline(s, v),
        "actions": actions(s, v),
        "journal_path": s.get("journal_path") or "",
    }
    if v:
        n = len(v.get("evidence", []))
        d["confidence"] = (v.get("confidence") or "low").capitalize()
        d["confidence_note"] = "confidence. %d journal line%s point%s at this." % (
            n, "" if n == 1 else "s", "s" if n == 1 else "")
        d["todo"] = sentences(v.get("fix"))
        d["cause"] = v.get("cause") or ""
        d["evidence"] = [("line %d" % e["line"] if e.get("line") else "", clean_line(e.get("text")))
                         for e in v.get("evidence", [])]
        others = [x for x in v.get("signals", []) if x["category"] != v["category"] and x["weight"]]
        d["other"] = "; ".join(x["cause"] for x in others)
        if v.get("category") == "startup":
            d["other"] = ""      # "unrecoverable error" text is the crash box, not damage
    else:
        d.update({"confidence": "", "confidence_note": "", "todo": [], "cause": "",
                  "evidence": [], "other": ""})
    return d


def plain_text(row):
    """The report as plain text, for the Copy button."""
    d = detail(row)
    lines = [d["headline"] + " " + d["headline_grey"], d["meta"], ""]
    if d["cause"]:
        lines += ["Likely cause: " + d["cause"], ""]
    if d["todo"]:
        lines.append("What to do:")
        lines += ["%d. %s" % (i + 1, t) for i, t in enumerate(d["todo"])]
        lines.append("")
    if d["evidence"]:
        lines.append("Journal lines:")
        lines += ["%-11s %s" % (a, b) for a, b in d["evidence"]]
    if d["journal_path"]:
        lines += ["", "Journal: " + d["journal_path"]]
    return "\n".join(lines)


# ------------------------------------------------------------- reset window

def cache_card(model, items, human_size):
    """One model in the Reset Local Copy list."""
    size = sum(i.get("size", 0) for i in items)
    damaged = bool(model.get("corrupt_seen"))
    return {
        "title": model.get("name") or "Unknown model",
        "is_link": bool(model.get("as_link")),
        "damaged": damaged,
        "badge": ("Failed to load %s" % (model["corrupt_seen"] or "")[:10]) if damaged else "",
        "sub": "%s%s, last used %s, %s cached" % (
            model.get("project_name") or "Project",
            ", linked model" if model.get("as_link") else "",
            (model.get("last_seen") or "?")[:10], human_size(size)),
    }


# ------------------------------------------------------------- restore points

KIND_WORDS = {"save": "after a save", "sync": "after a sync"}


def restore_card(snap):
    """Wording for one restore point in the Restore Points window."""
    from crashdetector.snapshots import human_size
    when = nice_time(snap.get("taken"))
    if snap.get("source") == "revit_backup":
        how = "Revit's own backup"
    else:
        how = "Taken %s" % KIND_WORDS.get(snap.get("kind"), "")
    sub = "%s  |  %s" % (how, human_size(snap.get("size") or 0))
    badge = ""
    if snap.get("before_crash"):
        badge = "Last copy before the crash at %s" % short_date(snap["before_crash"])
    return {"title": when, "model": snap.get("model") or "?", "sub": sub, "badge": badge}


def restore_intro(count, model):
    if not count:
        return ("No restore points yet. CrashDetector takes one after you save or sync, "
                "at most every 15 minutes, and keeps the last 3 for each model.")
    if model:
        return ("Pick a moment to go back to. The copy is restored as a new file next to the "
                "original, so %s itself is never touched." % model)
    return ("Pick a moment to go back to. The copy is restored as a new file, so the "
            "original model is never touched.")
