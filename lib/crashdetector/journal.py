# -*- coding: utf-8 -*-
"""Parse a Revit journal file into a Session dict.

PURE module: runs in pyRevit's IronPython 2.7 and in CPython 3 (tests).
No Revit API, no network. See docs/data-shapes.md for the Session shape.

Patterns were checked against real Revit 2025.5 and 2026.5 journals
(tests/fixtures/journals). Ones not seen in a real journal yet are marked
UNCONFIRMED below.
"""
from __future__ import print_function

import io
import os
import re

# ---------------------------------------------------------------- encoding

def detect_encoding(raw):
    """Return the text encoding of journal bytes.

    Journals are UTF-16 or ANSI depending on the Revit version. Check the
    BOM first, then null bytes, then UTF-8, and fall back to cp1252.
    """
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return "utf-16"
    if raw[:3] == b"\xef\xbb\xbf":
        return "utf-8-sig"
    head = raw[:4000]
    if head and head.count(b"\x00") > len(head) // 4:
        # UTF-16 without BOM: ASCII text has the null in the odd byte (LE)
        # or the even byte (BE).
        odd_nulls = head[1::2].count(b"\x00")
        even_nulls = head[0::2].count(b"\x00")
        return "utf-16-le" if odd_nulls >= even_nulls else "utf-16-be"
    try:
        raw.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        return "cp1252"


def read_lines(path):
    """Read a journal and return (lines, encoding). Lines have no line ends."""
    with io.open(path, "rb") as f:
        raw = f.read()
    enc = detect_encoding(raw)
    text = raw.decode(enc, "replace")
    return text.splitlines(), enc


# ---------------------------------------------------------------- patterns

_MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
           "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}

# 'C 07-Dec-2026 13:15:03.451;  started recording journal file
# Also 'E and 'H, often indented. (Lines from the web client log their own
# 12-hour times inside the text; those are not matched.)
RE_TIME = re.compile(
    r"^\s*'[A-Z] (\d{2})-([A-Za-z]{3})-(\d{4}) (\d{2}):(\d{2}):(\d{2})\.\d+;")

RE_BUILD = re.compile(r"^' Build:\s*(\S+)")
RE_RELEASE = re.compile(r"^' Release:\s*(\d{4})")
RE_LOAD_POINT = re.compile(r"Autodesk Revit (\d{4})\b")

# Jrn.Command "Ribbon"  , "Save the active project back to the Central Model , ID_FILE_SAVE_TO_CENTRAL"
RE_COMMAND = re.compile(r'^\s*Jrn\.Command\s+"([^"]*)"\s*,\s*"(.*?)\s*,\s*(ID_\w+)\s*"')

# Confirmed: sync = ID_FILE_SAVE_TO_CENTRAL (not ID_FILE_SAVE_TO_MASTER as
# the spec guessed). Save = ID_REVIT_FILE_SAVE, Save As = ID_REVIT_FILE_SAVE_AS.
SYNC_IDS = ("ID_FILE_SAVE_TO_CENTRAL", "ID_FILE_SAVE_TO_MASTER",
            "ID_FILE_SAVE_TO_CENTRAL_SHORTCUT")
RE_SAVE_ID = re.compile(r"^ID_\w*FILE_SAVE\w*$")
RE_OPEN_ID = re.compile(r"^ID_\w*(FILE_OPEN|OPEN_CLOUD|FILE_NEW)\w*$")

# ' [Jrn.Content.SyncWithCentral] 1    (Revit logs these when the operation ends)
RE_CONTENT = re.compile(r"\[Jrn\.Content\.(\w+)\]")
CONTENT_KIND = {
    "SyncWithCentral": "sync",
    "ReloadLatest": "sync",
    "SaveAs": "save",
    "Save": "save",
    "Open": "open",
    "Created": "open",
    "InternalOpen": "open",       # linked models being loaded
}

# Jrn.PushButton "Modal , Worksharing , Dialog_Revit_PartitionsEnable" , "OK, IDOK"
RE_DIALOG = re.compile(r'^\s*Jrn\.\w+\s+"Modal\s*,\s*(.*?)\s*,\s*(\w+)\s*"(?:\s*,\s*"([^"]*)")?')

# Jrn.Data "TaskDialogResult" , "Do you want to save changes to X.rvt?", "No", "IDNO"
# Confirmed (Revit 2025.2 fatal-error dialog); in real journals it is split
# over several lines with " _", which _join_statement puts back together.
RE_TASK_DIALOG = re.compile(r'^\s*Jrn\.Data\s+"TaskDialogResult"\s*,\s*"([^"]*)"\s*,\s*"([^"]*)"')
# ' 0:< Dump file: C:\...\Journals\journal.0142.0001.dmp   (UNCONFIRMED, web example)
RE_DUMP_LINE = re.compile(r"Dump file:\s*(.+?\.dmp)\b", re.I)

# Jrn.Data "File Name" , "IDOK" , "I:\...\Model.rvt"
RE_FILE_NAME = re.compile(r'^\s*Jrn\.Data\s+"File Name"\s*,\s*"IDOK"\s*,\s*"([^"]+)"')
RE_MODEL_EXT = re.compile(r"\.(rvt|rfa|rte|rft)$", re.I)

# ModelPath Created: Is server path = True, Region = "EMEA", Central server = "", Path = "CLD:\\EMEA\{...}\{...}Model.rvt"
RE_MODEL_PATH = re.compile(r'ModelPath Created: Is server path = (\w+),.*?Path = "([^"]+)"')
RE_WORKSHARING = re.compile(r"Rvt\.Attr\.Worksharing: (\w+)")
# Third Party Updater 'Revit: ObjectNumberingUpdater' registered for document '2536-ARK.rvt'.
# Logged while a document opens, just before its [Jrn.Content.Open] /
# [Jrn.Content.InternalOpen] (link) / [Jrn.Content.Created] marker.
RE_DOC_REGISTERED = re.compile(r"registered for document '([^']+)'")

# API_SUCCESS { Starting External Application: NAME, Class: C, Vendor : V, Assembly: A,  Assembly Version: X }
RE_ADDIN = re.compile(
    r"Starting External (DB )?Application: (.*?), Class: (.*?), Vendor : (.*?), "
    r"Assembly: (.*?)(?:,\s+Assembly Version: ([^\s}]+))?\s*\}")
# API_SUCCESS { Registering Idling event by application PyRevitLoader (b39107c3-...). }
RE_ADDIN_REGISTER = re.compile(r"by application (.+?) \(([0-9a-fA-F-]{36})\)")

RE_USERNAME = re.compile(r'^\s*"Username"\s*,\s*"([^"]*)"')
RE_MACHINE = re.compile(r"User's Machine Name ([^,]+),")

# Memory. Two kinds of line:
#  ' 1:< RAM Statistics:    33183 /    65230      1396=InUse     1564=Peak
#  ' 0:< ::141:: Delta VM: ...; RAM: Avail -13 -> 33181 MB, Used -5 -> 1396 MB
# "Used" is Revit's own use; Avail is free system RAM.
RE_RAM_STATS = re.compile(r"RAM Statistics:\s+(\d+)\s*/\s*(\d+)\s+(\d+)=InUse")
RE_RAM_DELTA = re.compile(
    r"RAM: Avail (?:[-+]?\d+ -> )?(\d+) MB, Used (?:[-+]?\d+ -> )?(\d+) MB")

# Errors and crash markers.
RE_CRASH = re.compile(r"captureTryCrash\s+(0x[0-9a-fA-F]+)")
# Confirmed on Revit 2025.2 crashes (journal.0022, journal.0067):
#  ' 0:< Exception occurred
#  'C 30-Sep-2024 19:14:13.494;   0:< ExceptionCode=0xc0000005 ExceptionFlags=0x00000000 ExceptionAddress=...
#  ' 0:< SLOG $19800548 2024-09-30 19:14:16.528 >Crash
#  ' 0:< TaskDialog "Revit has experienced a fatal error and cannot continue. "
#  'Id : TaskDialog_Fatal_Error_Occured
#  'C 30-Sep-2024 19:15:35.397;  program terminated
RE_CRASH_OTHER = re.compile(
    r"(ExceptionCode=0x[0-9a-fA-F]+|SLOG \S+ [\d-]+ [\d:.]+ >Crash\b|TaskDialog_Fatal_Error_Occured)")
RE_TERMINATED = re.compile(r";\s+program terminated\s*$")
# Crash reports send "abbreviated" journals: head, this line, then the tail.
RE_ABBREVIATED = re.compile(r"^File abbreviated\.\s*$")
RE_SYS_EXC = re.compile(r"System exception in (\S+)")
RE_ERROR = re.compile(
    r"(API_ERROR \{.*|DBG_WARN:.*|DBG_ERROR:.*|Missing ESSchema.*"
    r"|Exception occurred during Revit crash protection.*"
    r"|[Uu]nrecoverable error.*|[Ff]atal error.*|is corrupt.*"
    # network trouble with cloud / central models (seen in journal.0022, 0067)
    r"|\w*SocketException.*|An existing connection was forcibly closed.*"
    r"|No such host is known.*|Internet connection problem.*)")

# Confirmed on 10 clean Revit 2025 sessions (journal.0156 to 0165):
#  'C 30-Oct-2026 12:13:03.914;  <-desktop ExitNativeInstance
#  'C 30-Oct-2026 12:13:03.916;  finished recording journal file
# A crashed session ends with "program terminated" instead.
RE_CLEAN_END = re.compile(r"finished recording journal file", re.I)
RE_APP_EXIT = re.compile(r"ID_APP_EXIT")

# Failed opens of cloud models (confirmed on real journals,
# Revit 2025.5): Revit rebuilds a link from its caches, then
#  'C 07-Dec-2026 15:35:43.944;   4:< Collaborate: InsureLocalCopyIsUpToDate: RVT link "Autodesk Docs://Proj/Link.rvt" has been successfully recreated from its central model.
#  'C 07-Dec-2026 15:35:43.971;  DBG_INFO: An ArchiveException 105 corruptData is raised at line 516 of ...OpenDocumentTask.cpp: can't load archive header.: ...
#  'C 07-Dec-2026 15:35:49.005;   0:< openDocumentFileForUI: The model could not be opened: Some data in file an unnamed file needs to be recovered. ... (CArchiveException 105)
# The model the user asked for comes from the Model Browser:
#  Jrn.RibbonEvent "ModelBrowserOpenDocumentEvent:open:{""projectGuid"":""..."",""modelGuid"":""..."",""id"":null,""displayName"":""2536-ARK-X 1"",...
GUID_RX = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
RE_BROWSER_OPEN = re.compile(
    r'ModelBrowserOpenDocumentEvent:open:.*?projectGuid""?:""?(' + GUID_RX + r').*?modelGuid""?:""?('
    + GUID_RX + r').*?displayName""?:""?([^"]+)')
RE_LINK_RECREATED = re.compile(r'RVT link "([^"]+)" has been successfully recreated')
RE_ARCHIVE_EXC = re.compile(r"An ArchiveException (\d+) (\w+) is raised.*?: ([^:]*?)\.?:\s+line")
RE_OPEN_FAILED = re.compile(r"openDocumentFileForUI: The model could not be opened: (.+)")
RE_CLD_PATH = re.compile(r"^CLD:\\\\\w+\\\{(" + GUID_RX + r")\}.*\\\{(" + GUID_RX + r")\}([^\\]+)$")
ZERO_GUID = "00000000-0000-0000-0000-000000000000"

# Lines that are noise when showing "what happened last".
RE_NOISE = re.compile(
    r"Delta VM:|GUI Resource Usage|Jrn\.(MouseMove|Wheel|LButton|MButton|RButton)"
    r"|^\s*'?\s*,?\s*[-\d.]+(\s*,\s*[-\d.]+)*\s*_?\s*$|^\s*'?\s*$")

LAST_LINES = 60


# ---------------------------------------------------------------- helpers

def _iso(m):
    month = _MONTHS.get(m.group(2).lower())
    if not month:
        return None
    return "%s-%02d-%sT%s:%s:%s" % (m.group(3), month, m.group(1),
                                    m.group(4), m.group(5), m.group(6))


def _clean(text, limit=400):
    text = text.strip().lstrip("'").strip()
    text = re.sub(r"^\d+:<\s*", "", text)   # thread prefix " 0:< "
    if len(text) > limit:
        text = text[:limit] + "..."
    return text


def _join_statement(lines, i):
    """Join a Jrn statement continued with ' _' onto following lines."""
    parts = [lines[i].rstrip()]
    j = i
    while parts[-1].endswith("_") and j + 1 < len(lines):
        parts[-1] = parts[-1][:-1].rstrip()
        j += 1
        parts.append(lines[j].strip())
    return " ".join(parts)


def _continuation(lines, i, max_lines=12):
    """Comment continuation lines: start with "'" but carry no thread or
    time prefix (e.g. the body of a multi-line API_ERROR)."""
    out = []
    j = i + 1
    while j < len(lines) and len(out) < max_lines:
        s = lines[j]
        if not s.startswith("'") or s.startswith("' ") or RE_TIME.match(s):
            break
        out.append(s[1:].strip())
        j += 1
    return out


def _model_name(path):
    name = re.split(r"[\\/]", path)[-1]
    name = re.sub(r"^\{[0-9a-fA-F-]{36}\}", "", name)
    return name.replace("%20", " ")


def find_dump_files(journal_path):
    """Crash dump files next to a journal.

    Confirmed: Revit writes journal.NNNN.0001.dmp next to journal.NNNN.txt.
    Crash-report bundles (journal.NNNN.txt.extra*) are picked up too.
    """
    folder = os.path.dirname(journal_path)
    stem = os.path.splitext(os.path.basename(journal_path))[0]
    found = []
    try:
        names = os.listdir(folder)
    except (OSError, IOError):
        return found
    for name in names:
        low = name.lower()
        # Confirmed name: journal.0022.0001.dmp, next to journal.0022.txt
        if low.startswith(stem.lower() + ".") and (low.endswith(".dmp") or ".extra" in low):
            found.append(os.path.join(folder, name))
    return sorted(found)


# ---------------------------------------------------------------- parser

def new_session(journal_id, journal_path):
    return {
        "id": journal_id,
        "journal_path": journal_path,
        "revit_version": "", "revit_build": "",
        "user": "", "machine": "",
        "start": None, "end": None,
        "exit": "unknown",
        "exit_evidence": [],
        "models": [],
        "addins": [],
        "events": [],
        "ram": [],
        "dump_files": [],
        "last_lines": [],
        "tail": [],             # last_lines with line numbers: [{"line", "text"}]
        "encoding": "",
        "abbreviated": False,   # line numbers after the cut don't match the original
        # cloud models named anywhere in the journal (also ones that never
        # opened): {model_guid: {"name", "project_guid", "path"}}
        "cloud_models": {},
        # opens that failed: [{"t", "line", "message", "requested",
        #   "requested_guid", "suspect", "suspect_guid", "suspect_is_link",
        #   "evidence": [{"line", "text"}]}]
        "open_failures": [],
    }


def parse_journal(path, dump_files=None):
    """Parse a journal file. dump_files: list of dump paths, or None to look
    next to the journal."""
    lines, enc = read_lines(path)
    stem = os.path.splitext(os.path.basename(path))[0]
    if dump_files is None:
        dump_files = find_dump_files(path)
    session = parse_lines(lines, stem, path, dump_files)
    session["encoding"] = enc
    return session


def parse_lines(lines, journal_id="journal", journal_path="", dump_files=None):
    s = new_session(journal_id, journal_path)
    s["dump_files"] = list(dump_files or [])
    events = s["events"]
    models = {}          # name -> model dict, in order of first sight
    model_order = []
    paths = {}           # name -> (path, is_server_path) seen in the journal
    pending_doc = None   # last document name seen registering updaters
    active_model = None  # last model opened or created (not a link)
    src_stmt = [None]    # joined Jrn statement for the line being handled
    addins = {}
    addin_order = []
    stamp_build = ""
    now = None
    last_ram = None
    clean_line = None
    crash_lines = []
    app_exit_line = None
    terminated_line = None
    open_request = None   # {"name", "guid", "line"} from the Model Browser
    last_link = None      # {"name", "line", "text"} link rebuilt from cache
    last_archive = None   # {"line", "text"} ArchiveException

    def add_event(kind, text, lineno):
        # "src": the journal statement itself (shown as evidence);
        # "text": a short summary of it.
        src = src_stmt[0] if src_stmt[0] else _clean(lines[lineno - 1], 300)
        events.append({"t": now, "kind": kind, "text": text, "line": lineno,
                       "src": src})

    def add_model(name, link=False):
        m = models.get(name)
        if m is None:
            path, server = paths.get(name, (name, False))
            m = {"name": name, "path": path, "workshared": server,
                 "central": path if server else "", "link": link}
            models[name] = m
            model_order.append(name)
        elif not link:
            m["link"] = False
        return m

    for i, line in enumerate(lines):
        n = i + 1

        tm = RE_TIME.match(line)
        if tm:
            iso = _iso(tm)
            if iso:
                now = iso
                if s["start"] is None:
                    s["start"] = iso
                s["end"] = iso

        if i < 12:
            bm = RE_BUILD.match(line)
            if bm:
                stamp_build = bm.group(1)
            rm = RE_RELEASE.match(line)
            if rm:
                s["revit_version"] = rm.group(1)

        stripped = line.strip()
        src_stmt[0] = None

        # Jrn statements (may continue on the next lines)
        if stripped.startswith("Jrn."):
            stmt = _join_statement(lines, i)
            src_stmt[0] = _clean(re.sub(r"\s+", " ", stmt), 300)
            cm = RE_COMMAND.match(stmt)
            if cm:
                desc, cid = cm.group(2), cm.group(3)
                text = "%s (%s)" % (cid, desc.strip()) if desc.strip() else cid
                if cid in SYNC_IDS:
                    add_event("sync", "start: " + text, n)
                elif RE_SAVE_ID.match(cid):
                    add_event("save", "start: " + text, n)
                elif RE_OPEN_ID.match(cid):
                    add_event("open", "start: " + text, n)
                else:
                    add_event("command", text, n)
                if RE_APP_EXIT.search(cid):
                    app_exit_line = n
                continue
            fm = RE_FILE_NAME.match(stmt)
            if fm and RE_MODEL_EXT.search(fm.group(1)):
                paths[_model_name(fm.group(1))] = (fm.group(1), False)
                paths["<last file dialog>"] = (fm.group(1), False)
                continue
            tdm = RE_TASK_DIALOG.match(stmt)
            if tdm:
                add_event("dialog", "%s: %s" % (tdm.group(1), tdm.group(2)), n)
                continue
            dm = RE_DIALOG.match(stmt)
            if dm:
                text = dm.group(1)
                if dm.group(3):
                    text += ": " + dm.group(3).split(",")[0].strip()
                add_event("dialog", text, n)
                continue
            if stmt.lstrip().startswith("Jrn.RibbonEvent") and "OpenDocumentEvent" in stmt:
                add_event("open", "start: " + _clean(stmt, 120), n)
                bo = RE_BROWSER_OPEN.search(stmt)
                if bo:
                    name = bo.group(3)
                    if not RE_MODEL_EXT.search(name):
                        name += ".rvt"
                    open_request = {"name": name, "guid": bo.group(2).lower(), "line": n}
                    last_link = last_archive = None
                    s["cloud_models"].setdefault(bo.group(2).lower(), {
                        "name": name, "project_guid": bo.group(1).lower(), "path": ""})
            continue

        if stripped.startswith('"Username"'):
            um = RE_USERNAME.match(stripped)
            if um and not s["user"]:
                s["user"] = um.group(1)
            continue

        if "ModelPath Created" in line:
            mp = RE_MODEL_PATH.search(line)
            if mp:
                name = _model_name(mp.group(2))
                # keep the first path seen: later ones can be placeholders
                # ("CLD:\\GLOBAL\{00000000-...}")
                if name and name not in paths:
                    paths[name] = (mp.group(2), mp.group(1).lower() == "true")
                cp = RE_CLD_PATH.match(mp.group(2))
                if cp and cp.group(2) != ZERO_GUID:
                    g = cp.group(2).lower()
                    known = s["cloud_models"].get(g)
                    if known is None or not known["path"]:
                        s["cloud_models"][g] = {"name": _model_name(cp.group(3)),
                                                "project_guid": cp.group(1).lower(),
                                                "path": mp.group(2)}
            continue

        if "has been successfully recreated" in line:
            lk = RE_LINK_RECREATED.search(line)
            if lk:
                last_link = {"name": _model_name(lk.group(1)), "line": n, "text": _clean(line)}

        if "ArchiveException" in line and "is raised" in line:
            ax = RE_ARCHIVE_EXC.search(line)
            if ax:
                last_archive = {"line": n, "text": _clean(line)}
                add_event("error", "ArchiveException %s %s: %s" % ax.groups(), n)
                continue

        if "openDocumentFileForUI" in line:
            of = RE_OPEN_FAILED.search(line)
            if of:
                add_event("open_failed", _clean(of.group(1)), n)
                s["open_failures"].append(_open_failure(
                    now, n, _clean(of.group(1), 300), _clean(line, 300),
                    open_request, last_link, last_archive))
                last_link = last_archive = None
                continue

        if "registered for document" in line:
            dm = RE_DOC_REGISTERED.search(line)
            if dm:
                pending_doc = dm.group(1)

        if not s["machine"] and "Machine Name" in line:
            mm = RE_MACHINE.search(line)
            if mm:
                s["machine"] = mm.group(1).strip()

        if "Rvt.Attr.Worksharing" in line and active_model is not None:
            wm = RE_WORKSHARING.search(line)
            if wm and wm.group(1) not in ("Not", "NotWorkShared"):
                active_model["workshared"] = True

        if "[Jrn.Content." in line:
            cm = RE_CONTENT.search(line)
            if cm and cm.group(1) in CONTENT_KIND:
                what = cm.group(1)
                text = "done: " + what
                if what in ("Open", "Created", "InternalOpen") and pending_doc:
                    m = add_model(pending_doc, link=(what == "InternalOpen"))
                    if what != "InternalOpen":
                        active_model = m
                    text += " " + pending_doc
                    pending_doc = None
                elif what == "SaveAs" and active_model is not None:
                    new = paths.get("<last file dialog>")
                    if new:
                        active_model["path"] = new[0]
                        old = active_model["name"]
                        active_model["name"] = _model_name(new[0])
                        models[active_model["name"]] = models.pop(old)
                        model_order[model_order.index(old)] = active_model["name"]
                    text += " " + active_model["name"]
                add_event(CONTENT_KIND[what], text, n)
            continue

        if "Starting External" in line:
            am = RE_ADDIN.search(line)
            if am:
                name = am.group(2).strip()
                a = addins.get(name)
                if a is None:
                    a = {"name": name}
                    addins[name] = a
                    addin_order.append(name)
                a.update({
                    "vendor": am.group(4).strip(),
                    "assembly": am.group(5).strip(),
                    "version": am.group(6) or "",
                    "started": True,
                    "line": n,
                })
                continue

        if "by application" in line and "Registering" in line:
            rm = RE_ADDIN_REGISTER.search(line)
            if rm and rm.group(1) not in addins:
                name = rm.group(1)
                addins[name] = {"name": name, "vendor": "", "assembly": "",
                                "version": "", "started": False, "line": n}
                addin_order.append(name)

        if "RAM" in line:
            rs = RE_RAM_STATS.search(line)
            if rs:
                last_ram = {"t": now, "used_mb": int(rs.group(3)),
                            "avail_mb": int(rs.group(1)),
                            "total_mb": int(rs.group(2)), "line": n}
                s["ram"].append(last_ram)
                continue
            rd = RE_RAM_DELTA.search(line)
            if rd:
                total = last_ram["total_mb"] if last_ram else None
                last_ram = {"t": now, "used_mb": int(rd.group(2)),
                            "avail_mb": int(rd.group(1)),
                            "total_mb": total, "line": n}
                s["ram"].append(last_ram)
                continue

        if "Dump file" in line:
            dmp = RE_DUMP_LINE.search(line)
            if dmp and dmp.group(1) not in s["dump_files"]:
                s["dump_files"].append(dmp.group(1))
                crash_lines.append(n)
                add_event("error", _clean(line), n)
                continue

        co = RE_CRASH_OTHER.search(line)
        if co:
            crash_lines.append(n)
            add_event("error", _clean(co.group(1) if "SLOG" in co.group(1) else line), n)
            continue

        if RE_TERMINATED.search(line):
            terminated_line = n
            continue

        if RE_ABBREVIATED.match(line):
            s["abbreviated"] = True
            continue

        cr = RE_CRASH.search(line)
        if cr:
            crash_lines.append(n)
            add_event("error", "captureTryCrash " + cr.group(1), n)
            continue

        se = RE_SYS_EXC.search(line)
        if se:
            extra = [_clean(x) for x in lines[i + 1:i + 3]
                     if re.search(r"(for element|in dbview)", x)]
            src_stmt[0] = " ".join([_clean(line)] + extra)
            add_event("error", src_stmt[0], n)
            continue

        em = RE_ERROR.search(line)
        if em:
            text = em.group(1)
            if text.startswith("API_ERROR"):
                text = " ".join([text] + _continuation(lines, i, 2))
            src_stmt[0] = _clean(text, 300)
            add_event("error", _clean(text), n)
            continue

        if RE_CLEAN_END.search(line):
            clean_line = n

    _fill_failure_guids(s)
    s["addins"] = [addins[k] for k in addin_order]
    # Did Revit finish starting? (False: it failed during start-up.)
    s["started"] = bool(models) or any(e["kind"] in ("command", "open", "sync", "save") for e in events) or \
        any("doStartupWarnings" in line for line in lines)
    # opened models first, then links
    s["models"] = sorted([models[k] for k in model_order], key=lambda m: m["link"])

    if not s["revit_version"]:
        for line in lines[:120]:
            lm = RE_LOAD_POINT.search(line)
            if lm:
                s["revit_version"] = lm.group(1)
                break
    s["revit_build"] = _revit_build(s) or stamp_build

    if terminated_line and crash_lines:
        crash_lines.append(terminated_line)
    _set_exit(s, lines, clean_line, crash_lines, app_exit_line)
    s["tail"] = last_meaningful_lines(lines, with_numbers=True)
    s["last_lines"] = [t["text"] for t in s["tail"]]
    return s


def _open_failure(now, n, message, text, request, link, archive):
    """One failed open. The suspect is the link Revit had just rebuilt when
    the archive error came, else the model that was asked for."""
    f = {"t": now, "line": n, "message": message,
         "requested": request["name"] if request else "",
         "requested_guid": request["guid"] if request else "",
         "suspect": "", "suspect_guid": "", "suspect_is_link": False,
         "evidence": []}
    if link and archive and link["line"] <= archive["line"]:
        f["suspect"], f["suspect_is_link"] = link["name"], True
        f["evidence"].append({"line": link["line"], "text": link["text"]})
    elif request:
        f["suspect"], f["suspect_guid"] = request["name"], request["guid"]
    if archive:
        f["evidence"].append({"line": archive["line"], "text": archive["text"]})
    f["evidence"].append({"line": n, "text": text})
    return f


def _fill_failure_guids(s):
    by_name = dict((m["name"].lower(), g) for g, m in s["cloud_models"].items())
    for f in s["open_failures"]:
        if f["suspect"] and not f["suspect_guid"]:
            f["suspect_guid"] = by_name.get(f["suspect"].lower(), "")


def _revit_build(s):
    """Build number like 25.5.0.57, taken from Autodesk's own add-ins, which
    share Revit's version. Empty if not found."""
    if not s["revit_version"]:
        return ""
    major = s["revit_version"][2:]
    for a in s["addins"]:
        v = a.get("version", "")
        if a.get("vendor", "").startswith("ADSK") and v.startswith(major + "."):
            return v
    return ""


def _set_exit(s, lines, clean_line, crash_lines, app_exit_line):
    ev = s["exit_evidence"]
    if clean_line:
        s["exit"] = "clean"
        ev.append({"line": clean_line, "text": _clean(lines[clean_line - 1])})
        return
    if crash_lines:
        s["exit"] = "crash"
        for n in crash_lines[:2] + [x for x in crash_lines[-2:] if x not in crash_lines[:2]]:
            ev.append({"line": n, "text": _clean(lines[n - 1])})
        return
    if s["dump_files"]:
        s["exit"] = "crash"
        ev.append({"line": len(lines),
                   "text": "Journal ends without a clean exit; crash dump found: "
                           + os.path.basename(s["dump_files"][0])})
        return
    # No clean end and no crash signal: killed, still running, or a crash
    # that left no trace here. The parser can't tell them apart; the
    # classifier (Event Log) or the caller (is Revit still running?) decides.
    s["exit"] = "unknown"
    text = "Journal ends without a clean exit or crash marker"
    if app_exit_line:
        text += " (Exit was requested at line %d)" % app_exit_line
    ev.append({"line": len(lines), "text": text})


def last_meaningful_lines(lines, count=LAST_LINES, with_numbers=False):
    out = []
    for i in range(len(lines) - 1, -1, -1):
        line = lines[i]
        if RE_NOISE.search(line):
            continue
        text = line.strip()
        if not text:
            continue
        out.append({"line": i + 1, "text": text} if with_numbers else text)
        if len(out) >= count:
            break
    out.reverse()
    return out


if __name__ == "__main__":
    import json
    import sys
    for p in sys.argv[1:]:
        print(json.dumps(parse_journal(p), indent=1, ensure_ascii=False)[:20000])
