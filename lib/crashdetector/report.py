# -*- coding: utf-8 -*-
"""Find journals, parse them (with a cache), classify crashes and format the
Crash Report text.

PURE module: runs in pyRevit's IronPython 2.7 and in CPython 3 (tests).
The button script (Crash Report.pushbutton/script.py) only adds the Revit
and pyRevit UI around these functions.
"""
from __future__ import print_function

import io
import json
import os
import re

from crashdetector import classify, journal

RE_MAIN_JOURNAL = re.compile(r"^journal\.\d{4}\.txt$", re.I)
CACHE_VERSION = 3   # 3: sessions carry "started"

EXIT_LABEL = {"clean": "clean", "crash": "CRASH", "killed": "killed",
              "unknown": "unknown", "running": "running"}


# ------------------------------------------------------------- finding

def journal_dirs(localappdata, versions=None):
    """[(version, folder)] for installed Revit versions that have journals,
    newest version first. versions: list like ["2026"], or None for all."""
    root = os.path.join(localappdata, "Autodesk", "Revit")
    out = []
    try:
        names = os.listdir(root)
    except (OSError, IOError):
        return out
    for name in names:
        m = re.match(r"^Autodesk Revit (\d{4})$", name)
        if not m or (versions and m.group(1) not in versions):
            continue
        folder = os.path.join(root, name, "Journals")
        if os.path.isdir(folder):
            out.append((m.group(1), folder))
    out.sort(reverse=True)
    return out


def list_journals(folder, limit=None, since=None):
    """Main session journals (journal.NNNN.txt), newest first.
    since: a time.time() value; older journals are left out."""
    found = []
    try:
        names = os.listdir(folder)
    except (OSError, IOError):
        return found
    for name in names:
        if RE_MAIN_JOURNAL.match(name):
            p = os.path.join(folder, name)
            try:
                mt = os.path.getmtime(p)
            except OSError:
                continue
            if since is None or mt >= since:
                found.append((mt, p))
    found.sort(reverse=True)
    paths = [p for _, p in found]
    return paths[:limit] if limit else paths


# How many journals each button reads at most, and how far back (days).
# Kept small on purpose: the buttons run inside Revit and must feel quick.
SCOPE = {"preflight": (20, 30), "report": (15, 30), "dashboard": (60, 90),
         "watch": (20, 30), "restore": (20, 30), "reset": (20, 60), "speed": (40, 60)}


PER_VERSION = 3   # newest journals of each Revit version that are always read


def recent_journals(localappdata, versions, kind, now=None):
    """Newest journals over the given Revit versions, at most SCOPE[kind]."""
    import time
    limit, days = SCOPE[kind]
    since = (now or time.time()) - days * 86400
    found = []
    keep = []
    for _, folder in journal_dirs(localappdata, versions):
        mine = []
        for p in list_journals(folder, limit, since):
            try:
                mine.append((os.path.getmtime(p), p))
            except OSError:
                pass
        mine.sort(reverse=True)
        keep.extend(mine[:PER_VERSION])     # every version shows, even one used less
        found.extend(mine[PER_VERSION:])
    found.sort(reverse=True)
    picked = keep + found[:max(0, limit - len(keep))]
    picked.sort(reverse=True)
    return [p for _, p in picked]


# ------------------------------------------------------------- parsing

def _stamp(path):
    st = os.stat(path)
    return [int(st.st_mtime), int(st.st_size)]


def load_cache(cache_path):
    if not cache_path or not os.path.exists(cache_path):
        return {}
    try:
        with io.open(cache_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if data.get("version") != CACHE_VERSION:
            return {}
        return data.get("sessions", {})
    except (ValueError, IOError, OSError):
        return {}


def save_cache(cache_path, cache):
    if not cache_path:
        return
    folder = os.path.dirname(cache_path)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    tmp = cache_path + ".tmp"
    text = json.dumps({"version": CACHE_VERSION, "sessions": cache}, ensure_ascii=False)
    with io.open(tmp, "w", encoding="utf-8") as f:
        f.write(text if not isinstance(text, bytes) else text.decode("utf-8"))
    if os.path.exists(cache_path):
        os.remove(cache_path)
    os.rename(tmp, cache_path)


# Anything that may mean trouble: such a journal is always read in full.
TROUBLE = [b"System exception", b"could not be opened", b"ArchiveException", b"captureTryCrash",
           b"ExceptionCode=", b"Fatal", b"program terminated", b"Unrecoverable", b"File abbreviated"]
# Lines the parser needs to name the models (and saves, syncs, opens).
MODEL_LINES = [b"registered for document", b"[Jrn.Content.", b"Jrn.Data", b"ModelPath Created",
               b"Jrn.RibbonEvent", b"Rvt.Attr.Worksharing", b"Jrn.Command", b'"Username"']
CHUNK = 4 * 1024 * 1024


def _lines_with(block, words):
    """(offset, line) for every line in block that contains one of words,
    plus the lines a statement ending in '_' continues onto."""
    found = {}
    for w in words:
        pos = block.find(w)
        while pos != -1:
            start = block.rfind(b"\n", 0, pos) + 1
            end = block.find(b"\n", pos)
            end = len(block) if end == -1 else end
            while start not in found:
                line = block[start:end].rstrip(b"\r")
                found[start] = line
                if not line.endswith(b"_") or end >= len(block):
                    break
                start = end + 1
                end = block.find(b"\n", start)
                end = len(block) if end == -1 else end
            pos = block.find(w, end)
    return sorted(found.items())


def quick_check(path):
    """A session for a journal that ended cleanly with no sign of trouble,
    built from the few lines that name its models instead of every line.
    None: the journal needs a full read."""
    kept = []
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            head = f.read(8192)
            if b"\x00" in head[:400]:          # UTF-16: let the full parser handle it
                return None
            f.seek(max(0, size - 8192))
            tail = f.read()
            if b"finished recording journal file" not in tail:
                return None
            f.seek(0)
            carry = b""
            while True:
                chunk = f.read(CHUNK)
                block = carry + chunk
                if chunk:
                    cut = block.rfind(b"\n") + 1
                    block, carry = block[:cut], block[cut:]
                if not block:
                    break
                for m in TROUBLE:
                    if m in block:
                        return None
                kept.extend(line for _, line in _lines_with(block, MODEL_LINES))
                if not chunk:
                    break
    except (IOError, OSError):
        return None
    jid = os.path.splitext(os.path.basename(path))[0]
    text = [x.decode("cp1252", "replace") for x in kept]
    s = journal.parse_lines(text, jid, path, dump_files=[])
    s["exit"] = "clean"
    s["light"] = True
    s["exit_evidence"] = []
    s["start"] = s["end"] = None
    for line in head.decode("cp1252", "replace").splitlines():
        m = journal.RE_TIME.match(line)
        if m and not s["start"]:
            s["start"] = journal._iso(m)
        r = journal.RE_RELEASE.match(line)
        if r and not s["revit_version"]:
            s["revit_version"] = r.group(1)
        b = journal.RE_BUILD.match(line)
        if b and not s["revit_build"]:
            s["revit_build"] = b.group(1)
    for line in tail.decode("cp1252", "replace").splitlines():
        m = journal.RE_TIME.match(line)
        if m:
            s["end"] = journal._iso(m)
    return s


def load_sessions(paths, cache_path=None, current=None, on_progress=None, quick=False):
    """Parse journals, reusing cached results for unchanged files.

    current: path of the journal Revit is writing now. It is parsed fresh
    and its exit is shown as "running" (it hasn't ended).
    quick: journals that ended cleanly with no sign of trouble are not read
    line by line (much faster); they have no model names or events."""
    cache = load_cache(cache_path)
    sessions = []
    changed = False
    cur = os.path.normcase(os.path.abspath(current)) if current else None
    for i, p in enumerate(paths):
        if on_progress:
            on_progress(i, len(paths))
        key = os.path.normcase(os.path.abspath(p))
        try:
            stamp = _stamp(p)
        except OSError:
            continue
        hit = cache.get(key)
        if hit and hit.get("stamp") == stamp and key != cur and \
                (quick or not hit["session"].get("light")):
            s = hit["session"]
        else:
            s = quick_check(p) if quick and key != cur else None
            try:
                s = s or journal.parse_journal(p)
            except Exception as e:   # noqa: BLE001 - one bad journal must not stop the list
                s = journal.new_session(os.path.splitext(os.path.basename(p))[0], p)
                s["exit_evidence"] = [{"line": 0, "text": "Could not read: %s" % e}]
            if key != cur:
                cache[key] = {"stamp": stamp, "session": s}
                changed = True
        if key == cur:
            s = dict(s)
            s["exit"] = "running"
        sessions.append(s)
    if changed:
        try:
            save_cache(cache_path, cache)
        except (IOError, OSError):
            pass
    return sessions


# ------------------------------------------------------------- rows

def main_model_name(session):
    for m in session.get("models", []):
        if not m.get("link"):
            return m.get("name") or os.path.basename(m.get("path", ""))
    for f in reversed(session.get("open_failures", [])):
        if f.get("requested"):
            return f["requested"]
    return ""


def exit_label(session):
    if session.get("exit") == "clean" and session.get("open_failures"):
        return "OPEN FAILED"
    return EXIT_LABEL.get(session.get("exit"), session.get("exit"))


def build_rows(sessions, eventlog_for=None):
    """Classify every non-clean session. Returns rows newest first:
    {"session", "verdict", "label"}. eventlog_for(session) -> events list."""
    rows = []
    for s in sessions:
        verdict = None
        if s.get("exit") in ("crash", "unknown", "killed") or s.get("open_failures"):
            ev = eventlog_for(s) if eventlog_for else None
            verdict = classify.classify(s, eventlog=ev, history=sessions)
        rows.append({"session": s, "verdict": verdict, "label": row_label(s, verdict)})
    rows.sort(key=lambda r: r["session"].get("start") or "", reverse=True)
    return rows


def row_label(session, verdict):
    when = (session.get("end") or session.get("start") or "????-??-??T??:??")[:16].replace("T", " ")
    parts = [when, "Revit %s" % (session.get("revit_version") or "?"), exit_label(session)]
    if verdict:
        parts.append("%s (%s)" % (verdict["category"], verdict["confidence"]))
    model = main_model_name(session)
    if model:
        parts.append(model)
    parts.append(session.get("id", ""))
    return "  |  ".join(parts)


# ------------------------------------------------------------- report text

WHAT = {
    "addin": "Add-in", "graphics": "Graphics", "memory": "Memory",
    "corruption": "Model corruption", "sync": "Sync / network",
    "model_health": "Model health", "random": "Probably random",
    "unknown": "Unknown",
}


def format_report(session, verdict):
    """Markdown for pyRevit's output window."""
    lines = []
    lines.append("## %s, Revit %s (%s)" % (
        session.get("id", "?"), session.get("revit_version", "?"), session.get("revit_build") or "?"))
    lines.append("Started %s, ended %s. Exit: **%s**." % (
        _t(session.get("start")), _t(session.get("end")),
        exit_label(session)))
    model = main_model_name(session)
    if model:
        lines.append("Model: %s" % model)
    lines.append("")
    if verdict is None:
        lines.append("No crash in this session.")
        return "\n".join(lines)
    lines.append("### %s, %s confidence" % (WHAT.get(verdict["category"], verdict["category"]),
                                            verdict["confidence"]))
    lines.append("**Likely cause:** %s" % verdict["cause"])
    lines.append("")
    lines.append("**What to do:** %s" % verdict["fix"])
    lines.append("")
    lines.append("**Evidence** (journal lines):")
    lines.append("")
    lines.append("```")
    for e in verdict["evidence"]:
        where = "line %d" % e["line"] if e.get("line") else "     "
        lines.append("%-11s %s" % (where, e["text"][:220]))
    lines.append("```")
    others = [s for s in verdict.get("signals", []) if s["category"] != verdict["category"] and s["weight"]]
    if others:
        lines.append("")
        lines.append("Other signals, weaker: " + "; ".join(
            "%s (%s)" % (s["cause"], WHAT.get(s["category"], s["category"])) for s in others))
    lines.append("")
    lines.append("Verdicts are pattern matching on the journal, not proof. Check the lines above.")
    if session.get("journal_path"):
        lines.append("Journal: `%s`" % session["journal_path"])
    return "\n".join(lines)


def _t(iso):
    return (iso or "?").replace("T", " ")
