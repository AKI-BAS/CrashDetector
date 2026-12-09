# -*- coding: utf-8 -*-
"""Turn a parsed Session into a crash Verdict.

PURE module: runs in pyRevit's IronPython 2.7 and in CPython 3 (tests).
Regex rules and all wording live in rules.json so new patterns don't need
code changes. A few signals need more than a regex (memory, an add-in still
loading, an operation that never finished, repeat crashes); those are the
"checks" in rules.json, with their weights, thresholds and text.

Every verdict carries the journal lines it is based on. "random" and
"unknown" are valid answers.
"""
from __future__ import print_function

import io
import json
import os
import re
import string
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
RULES_PATH = os.path.join(HERE, "rules.json")

# Ties go to the category that is easiest to act on.
PRIORITY = ["addin", "memory", "corruption", "graphics", "sync", "model_health"]
MAX_EVIDENCE = 10


# ------------------------------------------------------------------ rules

def load_rules(path=RULES_PATH):
    with io.open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    for r in data["rules"]:
        r["_rx"] = re.compile(r["pattern"])
    return data


_RULES = None


def default_rules():
    global _RULES
    if _RULES is None:
        _RULES = load_rules()
    return _RULES


class _Blank(dict):
    def __missing__(self, key):
        return "?"


def _fill(text, values):
    try:
        return string.Formatter().vformat(
            text, (), _Blank((k, v) for k, v in values.items() if v is not None))
    except (ValueError, IndexError, KeyError):
        return text


# ------------------------------------------------------------------ time

def _dt(iso):
    if not iso:
        return None
    try:
        return datetime.strptime(iso, "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None


def crash_time(session):
    """Time of the first crash line, else the last time in the journal."""
    first = session["exit_evidence"][0]["line"] if session.get("exit_evidence") else None
    if first:
        for e in session["events"]:
            if e["line"] == first and e["t"]:
                return e["t"]
        best = None
        for e in session["events"]:
            if e["line"] <= first and e["t"]:
                best = e["t"]
        if best and session.get("exit") == "crash":
            return best
    return session.get("end")


def _in_window(t, start, end):
    d = _dt(t)
    if d is None:
        return True          # no time on the line: don't drop it
    return (start is None or d >= start) and (end is None or d <= end)


# ------------------------------------------------------------------ signals

def _signal(rule_id, category, weight, cause, fix, evidence, values=None, addin=None):
    values = values or {}
    return {"rule": rule_id, "category": category, "weight": weight,
            "cause": _fill(cause, values), "fix": _fill(fix, values),
            "evidence": evidence, "addin": addin}


def _regex_signals(session, rules, eventlog, t_crash):
    out = []
    t_end = _dt(session.get("end"))
    for r in rules["rules"]:
        rx = r["_rx"]
        hits = []
        values = {}
        scope = r.get("scope", "events")
        if scope == "events":
            start = None
            if r.get("window_min") and t_crash:
                start = _dt(t_crash) - timedelta(minutes=r["window_min"])
            kinds = r.get("kinds")
            for e in session["events"]:
                if kinds and e["kind"] not in kinds:
                    continue
                if not _in_window(e["t"], start, t_end):
                    continue
                m = rx.search(e["text"])
                if m:
                    hits.append({"line": e["line"], "text": e.get("src") or e["text"]})
                    if not values:
                        values = m.groupdict()
        elif scope == "tail":
            for t in session.get("tail", []):
                m = rx.search(t["text"])
                if m:
                    hits.append({"line": t["line"], "text": t["text"]})
                    if not values:
                        values = m.groupdict()
        elif scope == "eventlog":
            for ev in eventlog or []:
                m = rx.search(ev.get("text", ""))
                if m:
                    hits.append({"line": None, "text": _eventlog_line(ev)})
                    if not values:
                        values = m.groupdict()
        if hits:
            out.append(_signal(r["id"], r["category"], r["weight"], r["cause"],
                               r["fix"], hits[-3:], values))
    return out


def _eventlog_line(ev):
    return "Windows Event Log %s at %s: %s %s, exception %s" % (
        ev.get("event_id", 1000), ev.get("time", "?"), ev.get("module", "?"),
        ev.get("module_version", ""), ev.get("exception", "?"))


def _memory_signal(session, checks, t_crash):
    readings = [r for r in session.get("ram", []) if r.get("total_mb")]
    if not readings:
        return None
    end = _dt(t_crash)
    start = end - timedelta(minutes=5) if end else None
    stop = end + timedelta(minutes=1) if end else None
    recent = [r for r in readings if _in_window(r["t"], start, stop)] or readings[-1:]
    worst = min(recent, key=lambda r: float(r["avail_mb"]) / r["total_mb"])
    pct = 100.0 * worst["avail_mb"] / worst["total_mb"]
    values = {"avail": worst["avail_mb"], "total": worst["total_mb"],
              "used": worst["used_mb"], "pct": int(round(pct))}
    ev = [{"line": worst["line"],
           "text": "RAM: %d MB free of %d MB (%d%%), Revit using %d MB" % (
               worst["avail_mb"], worst["total_mb"], pct, worst["used_mb"])}]
    for key in ("memory_critical", "memory_low"):
        c = checks[key]
        if pct < c["free_pct"]:
            return _signal(key, c["category"], c["weight"], c["cause"], c["fix"], ev, values)
    return None


def _addin_loading_signal(session, checks):
    tail = session.get("tail") or []
    if not tail:
        return None
    first_tail_line = tail[0]["line"]
    for a in session.get("addins", []):
        if not a.get("started") and a.get("line", 0) >= first_tail_line:
            c = checks["addin_loading"]
            ev = [{"line": a["line"], "text": "Add-in %s registered events but never finished starting" % a["name"]}]
            return _signal("addin_loading", c["category"], c["weight"], c["cause"],
                           c["fix"], ev, {"addin": a["name"]}, addin=a["name"])
    return None


def _module_addin_signal(session, checks, eventlog):
    by_dll = {}
    for a in session.get("addins", []):
        asm = a.get("assembly") or ""
        if asm and not a.get("vendor", "").startswith("ADSK"):
            by_dll[re.split(r"[\\/]", asm)[-1].lower()] = a["name"]
    for ev in eventlog or []:
        module = (ev.get("module") or "").lower()
        if module in by_dll:
            c = checks["addin_faulting_module"]
            name = by_dll[module]
            return _signal("addin_faulting_module", c["category"], c["weight"], c["cause"],
                           c["fix"], [{"line": None, "text": _eventlog_line(ev)}],
                           {"addin": name, "module": ev.get("module")}, addin=name)
    return None


_DONE_FOR = [
    (re.compile(r"ID_FILE_SAVE_TO_(CENTRAL|MASTER)"), "sync", ("SyncWithCentral",), "a sync with central"),
    (re.compile(r"RELOAD_LATEST"), "sync", ("ReloadLatest",), "a reload latest"),
    (re.compile(r"FILE_SAVE_AS"), "save", ("SaveAs",), "a Save As"),
    (re.compile(r"FILE_SAVE"), "save", ("Save", "SaveAs"), "a save"),
    (re.compile(r"(FILE_OPEN|OPEN_CLOUD|FILE_NEW)"), "open", ("Open", "Created"), "opening a model"),
]


def _operation_signal(session, checks, t_crash):
    end = _dt(t_crash)
    start = end - timedelta(minutes=15) if end else None
    crash_line = session["exit_evidence"][0]["line"] if session.get("exit_evidence") else None
    events = [e for e in session["events"] if crash_line is None or e["line"] <= crash_line]
    for i in range(len(events) - 1, -1, -1):
        e = events[i]
        if not e["text"].startswith("start: ") or e["kind"] not in ("save", "sync", "open"):
            continue
        if not _in_window(e["t"], start, None):
            return None
        for rx, kind, done_names, what in _DONE_FOR:
            if rx.search(e["text"]):
                finished = [x for x in events[i + 1:]
                            if x["kind"] == kind and x["text"].startswith("done: ")
                            and x["text"][6:].split(" ")[0] in done_names]
                if finished:
                    return None
                key = "open_unfinished" if kind == "open" else "operation_unfinished"
                c = checks[key]
                return _signal(key, c["category"], c["weight"], c["cause"], c["fix"],
                               [{"line": e["line"], "text": e.get("src") or e["text"]}], {"what": what})
        return None
    return None


def model_key(session):
    for m in session.get("models", []):
        if not m.get("link"):
            return (m.get("central") or m.get("path") or m.get("name") or "").lower()
    return ""


def _repeat_signals(session, checks, history):
    out = []
    if not history:
        return out
    me = _dt(session.get("end")) or datetime.now()
    c = checks["repeat_model"]
    key = model_key(session)
    others = []
    for h in history:
        if h is session or h.get("id") == session.get("id") or h.get("exit") != "crash":
            continue
        hd = _dt(h.get("end"))
        if hd is None or abs((me - hd).days) > c["days"]:
            continue
        others.append(h)
    if key:
        same = [h for h in others if model_key(h) == key]
        if len(same) >= c["min_other_crashes"]:
            name = re.split(r"[\\/}]", key)[-1]
            ev = [{"line": None, "text": "%s crashed in %s too" % (name, ", ".join(h["id"] for h in same[:5]))}]
            out.append(_signal("repeat_model", c["category"], c["weight"], c["cause"], c["fix"], ev,
                               {"model": name, "count": len(same) + 1, "days": c["days"]}))
    ca = checks["repeat_addin"]
    pending = [a["name"] for a in session.get("addins", []) if not a.get("started")]
    for name in pending:
        same = [h for h in others
                if any(a["name"] == name and not a.get("started") for a in h.get("addins", []))]
        if len(same) >= ca["min_other_crashes"]:
            ev = [{"line": None, "text": "%s was also loading when %s stopped" % (name, ", ".join(h["id"] for h in same[:5]))}]
            out.append(_signal("repeat_addin", ca["category"], ca["weight"], ca["cause"], ca["fix"], ev,
                               {"addin": name, "count": len(same)}, addin=name))
    return out


# ------------------------------------------------------------------ verdict

def _open_failure_signals(session, checks):
    """A failed model open (Revit stays up, so the session ends clean)."""
    out = []
    for f in session.get("open_failures", []):
        c = checks["open_failed_link" if f.get("suspect_is_link") else "open_failed_model"]
        m = re.search(r"\((\w*Exception \d+)\)", f.get("message", ""))
        values = {"requested": f.get("requested") or "the model",
                  "suspect": f.get("suspect") or f.get("requested") or "the model",
                  "code": m.group(1) if m else "damaged data"}
        out.append(_signal("open_failed", c["category"], c["weight"], c["cause"], c["fix"],
                           f.get("evidence") or [{"line": f["line"], "text": f["message"]}],
                           values))
    return out[-1:]   # the latest failure speaks for the session


def signals(session, rules=None, eventlog=None, history=None):
    rules = rules or default_rules()
    checks = rules["checks"]
    t_crash = crash_time(session)
    out = _regex_signals(session, rules, eventlog, t_crash)
    for sig in (_memory_signal(session, checks, t_crash),
                _addin_loading_signal(session, checks),
                _module_addin_signal(session, checks, eventlog),
                _operation_signal(session, checks, t_crash)):
        if sig:
            out.append(sig)
    out.extend(_repeat_signals(session, checks, history))
    out.extend(_open_failure_signals(session, checks))
    return out


def classify(session, rules=None, eventlog=None, history=None):
    """Session -> Verdict, or None for a clean exit.

    eventlog: list of dicts from eventlog.parse_app_error (may be empty).
    history: other parsed Sessions, for repeat crashes.
    """
    if session.get("exit") == "clean" and not session.get("open_failures"):
        return None
    rules = rules or default_rules()
    checks = rules["checks"]
    th = rules["thresholds"]
    sigs = signals(session, rules, eventlog, history)

    scores = {}
    for s in sigs:
        scores[s["category"]] = scores.get(s["category"], 0) + s["weight"]
    best = None
    for cat in PRIORITY:
        if scores.get(cat, 0) > 0 and (best is None or scores[cat] > scores[best]):
            best = cat
    score = scores.get(best, 0) if best else 0

    exit_ev = list(session.get("exit_evidence") or [])
    if session.get("started", True) is False and session.get("exit") in ("crash", "unknown", "killed") \
            and best != "addin":
        return startup_failure(session, history, sigs, score)
    if best is None or score < th["low"]:
        key = "unknown" if session.get("exit") != "crash" else "random"
        c = checks[key]
        return {
            "category": c["category"], "confidence": "low",
            "evidence": exit_ev[:MAX_EVIDENCE], "cause": c["cause"], "fix": c["fix"],
            "addin": None, "score": score, "signals": sigs, "crash_time": crash_time(session),
        }

    if session.get("started", True) is False and session.get("exit") in ("crash", "unknown", "killed") \
            and best != "addin":
        return startup_failure(session, history, sigs, score)

    mine = sorted([s for s in sigs if s["category"] == best], key=lambda s: -s["weight"])
    confidence = "high" if score >= th["high"] else "medium" if score >= th["medium"] else "low"
    evidence = []
    for s in mine:
        for e in s["evidence"]:
            if e not in evidence:
                evidence.append(e)
    for e in (exit_ev[:1] if session.get("exit") != "clean" else []):
        if e not in evidence:
            evidence.append(e)
    evidence.sort(key=lambda e: (e["line"] is None, e["line"] or 0))
    addin = None
    if best == "addin":
        addin = next((s["addin"] for s in mine if s.get("addin")), None)
    return {
        "category": best,
        "confidence": confidence,
        "evidence": evidence[:MAX_EVIDENCE],
        "cause": mine[0]["cause"],
        "fix": mine[0]["fix"],
        "addin": addin,
        "score": score,
        "signals": sigs,
        "crash_time": crash_time(session),
    }


# ------------------------------------------------------------------ start-up

def versions_started(history, after):
    """Revit versions with a session that started fine at or after `after`
    (an ISO time): {version: newest start}."""
    out = {}
    for h in history or []:
        if h.get("exit") not in ("clean", "running") or not h.get("revit_version"):
            continue
        t = h.get("start") or ""
        if after and t < after[:19]:
            continue
        v = h["revit_version"]
        if t > out.get(v, ""):
            out[v] = t
    return out


def startup_failure(session, history, sigs, score):
    """Verdict for a Revit that stopped before it finished starting."""
    ver = session.get("revit_version") or "?"
    t = crash_time(session)
    n = len(session.get("addins") or [])
    if n:
        cause = ("Revit %s stopped while starting, after %d add-in%s had started and before any model "
                 "was opened." % (ver, n, "" if n == 1 else "s"))
    else:
        cause = "Revit %s stopped while starting, before any add-in had loaded." % ver
    fine = versions_started(history, t)
    others = sorted(v for v in fine if v != ver)
    if ver in fine:
        cause += " It has started fine since then, so it may have been a one-off."
    elif others:
        cause += " Revit %s started fine after that, so this PC and your account are fine; " \
                 "the problem is in Revit %s's own settings or install." % (" and ".join(others), ver)
    fix = ("This is not your model. Run Startup Doctor (it works with Revit closed): it tries a fresh "
           "Revit.ini and UI layout, graphics hardware off, a fresh web cache and add-ins off, one at a "
           "time, and puts each back if it does not help. If none helps, repair or reinstall Revit %s." % ver)
    if not n:
        fix += " Over Remote Desktop, also try starting it at the computer itself."
    evidence = list(session.get("exit_evidence") or [])[:2]
    first = evidence[0]["line"] if evidence and evidence[0].get("line") else None
    # what Revit was doing just before it stopped
    before = [x for x in (session.get("tail") or []) if x.get("text") and x.get("line")
              and (first is None or x["line"] < first)
              and "Delta VM" not in x["text"] and "GUI Resource" not in x["text"]
              and not re.search(r";\s*\d+:<\s*$", x["text"])]      # a bare time stamp
    seen = set(e.get("line") for e in evidence)
    for x in before[-3:]:
        if x["line"] not in seen:
            evidence.append({"line": x["line"], "text": x["text"]})
            seen.add(x["line"])
    evidence.sort(key=lambda e: (e["line"] is None, e["line"] or 0))
    return {"category": "startup", "confidence": "high" if not n else "medium",
            "evidence": evidence[:MAX_EVIDENCE], "cause": cause, "fix": fix, "addin": None,
            "score": score, "signals": sigs, "crash_time": t, "started_fine": fine}
