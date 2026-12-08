# -*- coding: utf-8 -*-
"""Reset the local copy (Collaboration Cache) of one cloud model.

When only YOUR computer says "Data in file X.rvt is corrupt and needs to be
manually recovered" while colleagues open the model fine, the damaged part is
usually your local cache of that model, not the model on ACC / BIM 360.
Moving the cache away makes Revit download a fresh copy on the next open.

Layout (confirmed in real journals, Revit 2025):
  %LOCALAPPDATA%\\Autodesk\\Revit\\Autodesk Revit 2025\\CollaborationCache\\
      <ADSK user id>\\<project guid>\\<model guid>.rvt          your local copy
      <ADSK user id>\\<project guid>\\<model guid>_backup\\     its backup folder
      <ADSK user id>\\<project guid>\\CentralCache\\<model guid>.rvt  (seen on a real PC)
      <ADSK user id>\\<project guid>\\LinkedModels\\<model guid>.rvt  (when linked)
      <ADSK user id>\\<project guid>\\LinkedModels\\CentralCache\\<model guid>.rvt
  %LOCALAPPDATA%\\Autodesk\\Revit\\PacCache\\<model guid>\\     download cache

Safety:
  * Nothing is deleted. Everything is MOVED into
    %LOCALAPPDATA%\\CrashDetector\\cache-backup\\<yyyymmdd-HHMM> <model>\\
    with a manifest.json, so undo() can put it all back.
  * If any move fails (file in use), the moves already done are rolled back.
  * Unsynced changes live in the local copy. They are kept in the backup
    folder, but they are no longer part of the model you open next.

PURE module: runs in pyRevit's IronPython 2.7 and in CPython 3 (tests).
"""
from __future__ import print_function

import io
import json
import os
import re
import shutil
import time

GUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
# CLD:\\EMEA\{project guid}ProjectName\{model guid}Model.rvt  (an extra
# folder level like \1\ can sit between project and model)
RE_CLD = re.compile(r"^CLD:\\\\(?P<region>[^\\]+)\\\{(?P<project>" + GUID + r")\}"
                    r"(?P<project_name>[^\\]*)\\(?:.*\\)?\{(?P<model>" + GUID + r")\}"
                    r"(?P<name>[^\\]+)$")
RE_CORRUPT = re.compile(r"(?:Data in file )?([^\\/:\"]+?\.rvt) is corrupt", re.I)
RE_GUID_NAME = re.compile(r"^(" + GUID + r")", re.I)
MANIFEST = "manifest.json"


# ------------------------------------------------------------- identify

def parse_cloud_path(path):
    """Cloud ids from a journal CLD path, or None for a file on disk."""
    m = RE_CLD.match(path or "")
    if not m:
        return None
    return {"region": m.group("region"), "project_guid": m.group("project").lower(),
            "project_name": m.group("project_name").replace("%20", " "),
            "model_guid": m.group("model").lower(),
            "name": m.group("name").replace("%20", " "), "path": path}


def corrupt_names(session):
    """Model file names Revit called corrupt in this session (lower case)."""
    names = set()
    texts = [e.get("src") or e.get("text", "") for e in session.get("events", [])]
    texts += [t.get("text", "") for t in session.get("tail", [])]
    for text in texts:
        for m in RE_CORRUPT.finditer(text or ""):
            names.add(m.group(1).strip().lower())
    return names


def known_cloud_models(sessions):
    """Cloud models seen in the parsed journal sessions, newest use first:
    [{name, project_name, project_guid, model_guid, revit_version, last_seen,
      as_link, crashed, corrupt_seen}]. One entry per model guid.
    corrupt_seen: time of the last session where Revit called it corrupt."""
    found = {}
    for s in sessions:
        when = s.get("end") or s.get("start") or ""
        bad = s.get("exit") in ("crash", "unknown", "killed")
        for m in s.get("models", []):
            info = parse_cloud_path(m.get("path"))
            if not info:
                continue
            key = info["model_guid"]
            e = found.get(key)
            if e is None:
                e = dict(info, name=m.get("name") or info["name"], revit_version="",
                         last_seen="", as_link=True, crashed=0, corrupt_seen="")
                found[key] = e
            if not m.get("link"):
                e["as_link"] = False
                if bad:
                    e["crashed"] += 1
            if when >= e["last_seen"]:
                e["last_seen"] = when
                e["revit_version"] = s.get("revit_version") or e["revit_version"]
    # Cloud models only named in the journal (a failed open registers none).
    for s in sessions:
        when = s.get("end") or s.get("start") or ""
        for g, cm in (s.get("cloud_models") or {}).items():
            e = found.get(g)
            if e is None:
                info = parse_cloud_path(cm.get("path")) or {}
                e = {"region": info.get("region", ""), "project_guid": cm.get("project_guid", ""),
                     "project_name": info.get("project_name", ""), "model_guid": g,
                     "name": cm.get("name", ""), "path": cm.get("path", ""),
                     "revit_version": s.get("revit_version", ""), "last_seen": when,
                     "as_link": True, "crashed": 0, "corrupt_seen": ""}
                found[g] = e
            elif not e.get("project_name") and cm.get("path"):
                e["project_name"] = (parse_cloud_path(cm["path"]) or {}).get("project_name", "")
        for f in s.get("open_failures") or []:
            e = found.get(f.get("suspect_guid") or "")
            if e is not None and when > e["corrupt_seen"]:
                e["corrupt_seen"] = when
    # Older wording: match "X.rvt is corrupt" by file name.
    by_name = {}
    for e in found.values():
        by_name.setdefault(e["name"].lower(), []).append(e)
    for s in sessions:
        when = s.get("end") or s.get("start") or ""
        for name in corrupt_names(s):
            for e in by_name.get(name, []):
                if when > e["corrupt_seen"]:
                    e["corrupt_seen"] = when
    return sorted(found.values(), key=lambda e: e["last_seen"], reverse=True)


# ------------------------------------------------------------- find

def revit_root(localappdata):
    return os.path.join(localappdata, "Autodesk", "Revit")


def cache_root(localappdata, version):
    return os.path.join(revit_root(localappdata), "Autodesk Revit %s" % version,
                        "CollaborationCache")


def _listdir(path):
    try:
        return sorted(os.listdir(path))
    except (OSError, IOError):
        return []


def _size(path):
    if os.path.isfile(path):
        return os.path.getsize(path)
    total = 0
    for folder, _, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(folder, f))
            except OSError:
                pass
    return total


def _mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0


def find_cache_items(localappdata, version, model_guid, project_guid=None,
                     include_links=True, include_pac=True):
    """Every cache file or folder that belongs to one model:
    [{path, kind, size, modified}]. kind: local, backup, central, link, other, pac."""
    g = model_guid.lower()
    items = []
    root = cache_root(localappdata, version)
    for user in _listdir(root):
        udir = os.path.join(root, user)
        if not os.path.isdir(udir):
            continue
        for proj in _listdir(udir):
            if project_guid and proj.lower() != project_guid.lower():
                continue
            pdir = os.path.join(udir, proj)
            if not os.path.isdir(pdir):
                continue
            for name in _listdir(pdir):
                low = name.lower()
                p = os.path.join(pdir, name)
                if low.startswith(g):
                    rest = low[len(g):]
                    kind = "local" if rest == ".rvt" else ("backup" if rest == "_backup" else "other")
                    items.append(_item(p, kind))
                elif low == "centralcache" and os.path.isdir(p):
                    for sub in _listdir(p):
                        if sub.lower().startswith(g):
                            items.append(_item(os.path.join(p, sub), "central"))
                elif include_links and low == "linkedmodels" and os.path.isdir(p):
                    for sub in _listdir(p):
                        sp = os.path.join(p, sub)
                        if sub.lower().startswith(g):
                            items.append(_item(sp, "link"))
                        elif sub.lower() == "centralcache" and os.path.isdir(sp):
                            # LinkedModels\CentralCache\<guid>.rvt (journal.0276)
                            for sub2 in _listdir(sp):
                                if sub2.lower().startswith(g):
                                    items.append(_item(os.path.join(sp, sub2), "link"))
    if include_pac:
        pac = os.path.join(revit_root(localappdata), "PacCache")
        for name in _listdir(pac):
            if name.lower() == g:
                items.append(_item(os.path.join(pac, name), "pac"))
    return items


def _item(path, kind):
    return {"path": path, "kind": kind, "size": _size(path), "modified": _mtime(path)}


def list_cached_models(localappdata, version):
    """Model guids that have a local copy in the cache (for models no journal
    names): [{model_guid, project_guid, path, size, modified}]."""
    out = []
    root = cache_root(localappdata, version)
    for user in _listdir(root):
        udir = os.path.join(root, user)
        for proj in _listdir(udir):
            pdir = os.path.join(udir, proj)
            for name in _listdir(pdir):
                m = RE_GUID_NAME.match(name)
                if m and name.lower().endswith(".rvt") and os.path.isfile(os.path.join(pdir, name)):
                    p = os.path.join(pdir, name)
                    out.append({"model_guid": m.group(1).lower(), "project_guid": proj.lower(),
                                "path": p, "size": _size(p), "modified": _mtime(p)})
    out.sort(key=lambda e: e["modified"], reverse=True)
    return out


# ------------------------------------------------------------- move

def _safe_name(text):
    return re.sub(r'[\\/:*?"<>|]+', "_", text or "model").strip() or "model"


def plan_reset(items, localappdata, backup_root, model_name, now=None):
    """[(src, dest)] moving each item into one new backup folder, keeping its
    path relative to %LOCALAPPDATA%\\Autodesk\\Revit."""
    stamp = time.strftime("%Y%m%d-%H%M", time.localtime(now))
    base = os.path.join(backup_root, "%s %s" % (stamp, _safe_name(model_name)))
    folder, n = base, 2
    while os.path.exists(folder):
        folder = "%s (%d)" % (base, n)
        n += 1
    root = revit_root(localappdata)
    plan = []
    for it in items:
        rel = os.path.relpath(it["path"], root)
        if rel.startswith(".."):
            raise ValueError("Not inside the Revit cache: %s" % it["path"])
        plan.append((it["path"], os.path.join(folder, rel)))
    return folder, plan


def _move(src, dest):
    parent = os.path.dirname(dest)
    if not os.path.isdir(parent):
        os.makedirs(parent)
    shutil.move(src, dest)


def execute(folder, plan, model, mover=None):
    """Move everything in plan. All or nothing: on any failure the moves done
    so far are put back and the error is raised. Writes manifest.json."""
    mover = mover or _move
    if not plan:
        raise ValueError("Nothing to move.")
    for src, dest in plan:
        if os.path.exists(dest):
            raise ValueError("Backup target already exists: %s" % dest)
    done = []
    try:
        for src, dest in plan:
            mover(src, dest)
            done.append((src, dest))
    except Exception:
        for src, dest in reversed(done):
            try:
                _move(dest, src)
            except Exception:   # noqa: BLE001 - keep rolling back the rest
                pass
        raise
    manifest = {"model": model, "moved": [{"from": s, "to": d} for s, d in plan],
                "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    with io.open(os.path.join(folder, MANIFEST), "w", encoding="utf-8") as f:
        f.write(_u(json.dumps(manifest, indent=2)))
    return manifest


def _u(text):
    return text.decode("ascii") if isinstance(text, bytes) else text


def list_backups(backup_root):
    """Backup folders with a manifest, newest first: [(folder, manifest)]."""
    out = []
    for name in _listdir(backup_root):
        mpath = os.path.join(backup_root, name, MANIFEST)
        if os.path.isfile(mpath):
            try:
                with io.open(mpath, encoding="utf-8") as f:
                    out.append((os.path.join(backup_root, name), json.loads(f.read())))
            except (OSError, IOError, ValueError):
                pass
    out.sort(key=lambda x: x[1].get("at", ""), reverse=True)
    return out


def undo(folder, manifest, mover=None):
    """Put a reset back. Refuses if Revit has already made a new copy in the
    same place (that new copy is never overwritten)."""
    mover = mover or _move
    plan = [(m["to"], m["from"]) for m in manifest.get("moved", [])]
    clash = [d for _, d in plan if os.path.exists(d)]
    if clash:
        raise ValueError("Revit has already made a new local copy. Move these "
                         "away first, then undo again:\n" + "\n".join(clash))
    execute_back = []
    try:
        for src, dest in plan:
            mover(src, dest)
            execute_back.append((src, dest))
    except Exception:
        for src, dest in reversed(execute_back):
            try:
                _move(dest, src)
            except Exception:   # noqa: BLE001
                pass
        raise
    os.rename(os.path.join(folder, MANIFEST), os.path.join(folder, MANIFEST + ".undone"))


# ------------------------------------------------------------- text

def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return ("%d %s" % (n, unit)) if unit == "B" else ("%.1f %s" % (n, unit))
        n /= 1024.0


KIND_TEXT = {"local": "your local copy", "central": "cached central copy", "backup": "its backup folder",
             "link": "copy used when it is linked", "pac": "download cache",
             "other": "other cache file"}


def describe(items, localappdata):
    root = revit_root(localappdata)
    lines = []
    for it in items:
        lines.append("%s (%s, %s)" % (os.path.relpath(it["path"], root),
                                      KIND_TEXT.get(it["kind"], it["kind"]),
                                      human_size(it["size"])))
    return lines
