# -*- coding: utf-8 -*-
"""Switch an add-in off and on again, by moving its manifest.

PURE module (file moves only): runs in IronPython 2.7 and CPython 3 (tests).

Revit loads add-ins from .addin files in
    %APPDATA%\\Autodesk\\Revit\\Addins\\<version>        (this user)
    %PROGRAMDATA%\\Autodesk\\Revit\\Addins\\<version>    (all users, often needs admin)
and from *.bundle folders in ...\\Autodesk\\ApplicationPlugins.
Switching off MOVES that file or folder into
%LOCALAPPDATA%\\CrashDetector\\disabled-addins and writes down where it came
from. Switching on moves it back. Nothing is deleted. It takes effect the
next time Revit starts.
"""
from __future__ import print_function

import io
import json
import os
import re
import shutil
import time

RECORD = "disabled.json"
RE_NAME = re.compile(r"<Name>\s*(.*?)\s*</Name>", re.I | re.S)


def addin_dirs(appdata, programdata, version):
    return [os.path.join(appdata, "Autodesk", "Revit", "Addins", str(version)),
            os.path.join(programdata, "Autodesk", "Revit", "Addins", str(version))]


def bundle_of(assembly):
    """The *.bundle folder an add-in's assembly lives in, or ''."""
    m = re.search(r"^(.*?\\ApplicationPlugins\\[^\\]+\.bundle)(?:\\|$)", assembly or "", re.I)
    return m.group(1) if m else ""


def names_in(text):
    return [n for n in RE_NAME.findall(text or "") if n]


def _read(path):
    try:
        with io.open(path, "r", encoding="utf-8-sig", errors="replace") as f:
            return f.read()
    except (IOError, OSError):
        return ""


def find(name, manifest_file, assembly, dirs, exists=os.path.exists, listdir=os.listdir, read=_read):
    """Where an add-in comes from: {kind: addin|bundle, path, names} or None.
    manifest_file: from the journal's [Jrn.AddInManifest] line, if any."""
    b = bundle_of(assembly)
    if b and exists(b):
        return {"kind": "bundle", "path": b, "names": [name]}
    for d in dirs:
        if manifest_file:
            p = os.path.join(d, manifest_file)
            if exists(p):
                return {"kind": "addin", "path": p, "names": names_in(read(p)) or [name]}
    for d in dirs:
        try:
            files = listdir(d)
        except OSError:
            continue
        for f in files:
            if not f.lower().endswith(".addin"):
                continue
            p = os.path.join(d, f)
            names = names_in(read(p))
            if name in names:
                return {"kind": "addin", "path": p, "names": names}
    return None


def load_record(root):
    p = os.path.join(root, RECORD)
    if not os.path.exists(p):
        return []
    try:
        with io.open(p, "r", encoding="utf-8") as f:
            return json.load(f)
    except (ValueError, IOError, OSError):
        return []


def save_record(root, entries):
    if not os.path.isdir(root):
        os.makedirs(root)
    text = json.dumps(entries, ensure_ascii=False, indent=1)
    with io.open(os.path.join(root, RECORD), "w", encoding="utf-8") as f:
        f.write(text if not isinstance(text, bytes) else text.decode("utf-8"))


def target(root, version, src, now, exists=os.path.exists):
    """A free place for src inside root\\<version>."""
    base = os.path.join(root, str(version), os.path.basename(src.rstrip("\\/")))
    if not exists(base):
        return base
    return "%s.%s" % (base, re.sub(r"\D", "", now)[:12])


def switch_off(found, root, version, name, mover=shutil.move, now=None):
    """Move the manifest or bundle away. Returns the record entry."""
    now = now or time.strftime("%Y-%m-%dT%H:%M:%S")
    dest = target(root, version, found["path"], now)
    folder = os.path.dirname(dest)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    mover(found["path"], dest)
    entry = {"name": name, "names": found["names"], "kind": found["kind"], "from": found["path"],
             "to": dest, "version": str(version), "when": now}
    entries = load_record(root)
    entries.append(entry)
    save_record(root, entries)
    return entry


def switch_on(entry, root, mover=shutil.move, exists=os.path.exists):
    """Move it back. Refuses if something is already in its old place."""
    if exists(entry["from"]):
        raise IOError("%s is already back in place (maybe reinstalled)." % entry["from"])
    if not exists(entry["to"]):
        raise IOError("The switched-off copy is missing: %s" % entry["to"])
    parent = os.path.dirname(entry["from"])
    if not os.path.isdir(parent):
        os.makedirs(parent)
    mover(entry["to"], entry["from"])
    entries = [e for e in load_record(root) if e.get("to") != entry["to"]]
    save_record(root, entries)


def why_not(err):
    """Plain words for a failed move."""
    text = str(err)
    low = text.lower()
    if "denied" in low or "unauthorized" in low or "errno 13" in low:
        return ("Windows needs administrator rights to change add-ins installed for all users. "
                "Start Revit with Run as administrator once and try again, or ask IT.")
    return text
