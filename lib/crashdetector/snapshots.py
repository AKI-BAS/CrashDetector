# -*- coding: utf-8 -*-
"""Restore points: copies of a model taken after each save and sync.

PURE module: runs in pyRevit's IronPython 2.7 and in CPython 3 (tests).

Rules (CLAUDE.md):
- Never overwrite or delete a user's model. Restore writes a NEW file,
  <Model>_RESTORED_<yyyymmdd-HHMM>.rvt. Cleanup only deletes our own
  snapshot files inside the snapshot root.
- Never block Revit. The hook only decides and starts a copy in a separate
  Windows process (copy_command); the file name carries everything we need,
  so no index has to be written after the copy.

Layout:
  <root>\\<Model>_<key>\\source.json
  <root>\\<Model>_<key>\\<Model>_<yyyymmdd-HHMMSS>_<journal.NNNN>_<save|sync>.rvt
"""
from __future__ import print_function

import hashlib
import io
import json
import os
import re
import shutil
from datetime import datetime

SETTINGS = {
    "enabled": True,
    "keep_per_model": 3,
    "max_total_gb": 5,
    "max_disk_pct": 10,          # never more than this share of the free disk space
    "max_age_days": 7,           # older copies go (the newest per model stays)
    "min_minutes": 15,
    "folder": "",                # empty: %LOCALAPPDATA%\CrashDetector\snapshots
}

RE_SNAP = re.compile(r"^(?P<stem>.+)_(?P<stamp>\d{8}-\d{6})_(?P<session>[\w.]+?)_(?P<kind>save|sync)\.rvt$",
                     re.I)
RE_REVIT_BACKUP = r"^%s\.(\d{4})\.rvt$"
PARTIAL = ".partial"


# ------------------------------------------------------------- settings

def load_settings(app_dir):
    s = dict(SETTINGS)
    try:
        with io.open(os.path.join(app_dir, "settings.json"), "r", encoding="utf-8") as f:
            s.update(json.load(f).get("restore_points", {}))
    except (IOError, OSError, ValueError):
        pass
    if not s.get("folder"):
        s["folder"] = os.path.join(app_dir, "snapshots")
    return s


# ------------------------------------------------------------- naming

def stem(model_name):
    name = os.path.basename((model_name or "model").replace("\\", "/").split("/")[-1])
    if name.lower().endswith(".rvt"):
        name = name[:-4]
    return re.sub(r'[<>:"/\\|?*\s]+', "_", name).strip("._") or "model"


def model_key(identity):
    """Stable short id for a model: its central / cloud path, or its file path."""
    text = (identity or "").replace("\\", "/").lower()
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:8]


def model_folder(root, model_name, identity):
    return os.path.join(root, "%s_%s" % (stem(model_name), model_key(identity)))


def stamp(iso):
    return iso[0:4] + iso[5:7] + iso[8:10] + "-" + iso[11:13] + iso[14:16] + iso[17:19]


def unstamp(st):
    return "%s-%s-%sT%s:%s:%s" % (st[0:4], st[4:6], st[6:8], st[9:11], st[11:13], st[13:15])


def snapshot_name(model_name, now, session, kind):
    session = re.sub(r"[^\w.]", "", session or "session") or "session"
    return "%s_%s_%s_%s.rvt" % (stem(model_name), stamp(now), session, kind)


# ------------------------------------------------------------- reading

def read_source(folder):
    try:
        with io.open(os.path.join(folder, "source.json"), "r", encoding="utf-8") as f:
            return json.load(f)
    except (IOError, OSError, ValueError):
        return {}


def write_source(folder, info):
    if not os.path.isdir(folder):
        os.makedirs(folder)
    text = json.dumps(info, ensure_ascii=False)
    if isinstance(text, bytes):
        text = text.decode("utf-8")
    with io.open(os.path.join(folder, "source.json"), "w", encoding="utf-8") as f:
        f.write(text)


def list_snapshots(root):
    """All finished snapshots under root, newest first:
    [{model, folder, path, taken, size, session, kind, source, origin}]."""
    out = []
    try:
        folders = os.listdir(root)
    except (IOError, OSError):
        return out
    for d in folders:
        folder = os.path.join(root, d)
        if not os.path.isdir(folder):
            continue
        src = read_source(folder)
        for name in os.listdir(folder):
            m = RE_SNAP.match(name)
            if not m:
                continue
            p = os.path.join(folder, name)
            try:
                size = os.path.getsize(p)
            except OSError:
                continue
            out.append({"model": src.get("model") or (m.group("stem") + ".rvt"), "folder": folder,
                        "path": p, "taken": unstamp(m.group("stamp")), "size": size,
                        "session": m.group("session"), "kind": m.group("kind").lower(),
                        "source": "crashdetector", "origin": src.get("origin", ""),
                        "restore_dir": src.get("restore_dir", "")})
    out.sort(key=lambda s: s["taken"], reverse=True)
    return out


def revit_backups(model_path):
    """Revit's own backups next to a local model file (Model.0001.rvt ...)."""
    out = []
    if not model_path or not os.path.isfile(model_path):
        return out
    folder = os.path.dirname(model_path)
    rx = re.compile(RE_REVIT_BACKUP % re.escape(os.path.splitext(os.path.basename(model_path))[0]), re.I)
    for name in os.listdir(folder):
        if rx.match(name):
            p = os.path.join(folder, name)
            t = datetime.fromtimestamp(os.path.getmtime(p)).strftime("%Y-%m-%dT%H:%M:%S")
            out.append({"model": os.path.basename(model_path), "folder": folder, "path": p,
                        "taken": t, "size": os.path.getsize(p), "session": "", "kind": "save",
                        "source": "revit_backup", "origin": model_path, "restore_dir": folder})
    out.sort(key=lambda s: s["taken"], reverse=True)
    return out


# ------------------------------------------------------------- deciding

def _minutes(a, b):
    fmt = "%Y-%m-%dT%H:%M:%S"
    return (datetime.strptime(b[:19], fmt) - datetime.strptime(a[:19], fmt)).total_seconds() / 60.0


def due(folder, now, min_minutes):
    """True when the newest snapshot in folder is at least min_minutes old."""
    newest = ""
    try:
        for name in os.listdir(folder):
            m = RE_SNAP.match(name) or (name.endswith(PARTIAL) and RE_SNAP.match(name[:-len(PARTIAL)]))
            if m:
                newest = max(newest, unstamp(m.group("stamp")))
    except (IOError, OSError):
        return True
    return not newest or _minutes(newest, now) >= min_minutes


def _inside(root, path):
    root = os.path.normcase(os.path.abspath(root)).rstrip("\\/") + os.sep
    return os.path.normcase(os.path.abspath(path)).startswith(root)


def budget_bytes(settings, free_bytes, used_bytes):
    """How much space restore points may use: max_total_gb, but never more
    than max_disk_pct of the free space (counting what they already use)."""
    cap = float(settings.get("max_total_gb", 5)) * 1024 ** 3
    if free_bytes is not None:
        pct = float(settings.get("max_disk_pct", 10)) / 100.0
        cap = min(cap, (free_bytes + used_bytes) * pct)
    return int(cap)


def used_bytes(root):
    return sum(s["size"] for s in list_snapshots(root))


def cleanup_plan(root, keep_per_model, max_total_bytes, now=None, max_age_days=None):
    """Our own files to delete: oldest snapshots past the limits, copies older
    than max_age_days (the newest of each model always stays), and copies
    that never finished (.partial, older than a day). Only ever files inside
    root whose names match the snapshot pattern."""
    snaps = [s for s in list_snapshots(root) if s["source"] == "crashdetector"]
    drop = []
    by_model = {}
    for s in snaps:                         # newest first
        by_model.setdefault(s["folder"], []).append(s)
    for items in by_model.values():
        drop.extend(items[keep_per_model:])
        if now and max_age_days:
            drop.extend(s for s in items[1:keep_per_model]
                        if _minutes(s["taken"], now) > max_age_days * 24 * 60)
    kept = [s for s in snaps if s not in drop]
    total = sum(s["size"] for s in kept)
    for s in reversed(kept):                # oldest first
        if total <= max_total_bytes:
            break
        drop.append(s)
        total -= s["size"]
    paths = [s["path"] for s in drop]
    if now:
        for s_folder in set(s["folder"] for s in snaps) | set(_folders(root)):
            for name in _names(s_folder):
                if name.endswith(PARTIAL):
                    m = RE_SNAP.match(name[:-len(PARTIAL)])
                    if m and _minutes(unstamp(m.group("stamp")), now) > 24 * 60:
                        paths.append(os.path.join(s_folder, name))
    return [p for p in paths if _inside(root, p) and
            (RE_SNAP.match(os.path.basename(p)) or os.path.basename(p).endswith(PARTIAL))]


def _folders(root):
    try:
        return [os.path.join(root, d) for d in os.listdir(root) if os.path.isdir(os.path.join(root, d))]
    except (IOError, OSError):
        return []


def _names(folder):
    try:
        return os.listdir(folder)
    except (IOError, OSError):
        return []


def apply_cleanup(root, paths, remover=os.remove):
    done = []
    for p in paths:
        if not _inside(root, p):
            continue
        try:
            remover(p)
            done.append(p)
        except (IOError, OSError):
            pass
    return done


def copy_command(src, dest):
    """A Windows command that copies src to dest.partial, then renames it.
    Runs in its own process, so Revit never waits for it."""
    part = dest + PARTIAL
    return ["cmd.exe", "/c", 'copy /y "%s" "%s" >nul && move /y "%s" "%s" >nul' % (src, part, part, dest)]


def plan_snapshot(settings, model_name, identity, src, now, session, kind,
                  free_bytes=None, src_size=None, budget=None):
    """Decide whether to take a restore point. Returns (plan, reason):
    plan is {folder, dest, command, source} or None, reason says why not."""
    if not settings.get("enabled", True):
        return None, "off"
    if not src or not os.path.isfile(src):
        return None, "no local file"
    root = settings["folder"]
    if _inside(root, src):
        return None, "model is inside the snapshot folder"
    folder = model_folder(root, model_name, identity)
    if not due(folder, now, settings.get("min_minutes", 15)):
        return None, "too soon"
    size = src_size if src_size is not None else os.path.getsize(src)
    if free_bytes is not None and free_bytes < size * 2 + 1024 ** 3:
        return None, "not enough disk space"
    if budget is not None and size > budget:
        return None, "model is larger than the space allowed for restore points"
    dest = os.path.join(folder, snapshot_name(model_name, now, session, kind))
    if os.path.exists(dest):
        return None, "already taken"
    return {"folder": folder, "dest": dest, "command": copy_command(src, dest),
            "source": src}, ""


# ------------------------------------------------------------- restoring

def restored_path(folder, model_name, now):
    """<Model>_RESTORED_<yyyymmdd-HHMM>.rvt in folder; never an existing file."""
    base = "%s_RESTORED_%s" % (stem(model_name), stamp(now)[:13])
    path = os.path.join(folder, base + ".rvt")
    n = 2
    while os.path.exists(path):
        path = os.path.join(folder, "%s_%d.rvt" % (base, n))
        n += 1
    return path


def restore(snapshot, dest_folder, now, copier=shutil.copyfile):
    """Copy a snapshot to a NEW file. Returns its path. Never overwrites."""
    if not os.path.isdir(dest_folder):
        os.makedirs(dest_folder)
    dest = restored_path(dest_folder, snapshot["model"], now)
    if os.path.exists(dest):
        raise IOError("%s already exists" % dest)
    copier(snapshot["path"], dest)
    return dest


def restore_folder(snapshot, documents):
    """Where a restored copy goes: next to the original if that folder exists,
    else Documents\\CrashDetector Restored (cloud models have no folder)."""
    d = snapshot.get("restore_dir") or ""
    if d and os.path.isdir(d):
        return d
    return os.path.join(documents, "CrashDetector Restored")


def mark_crashes(snaps, rows):
    """Add 'before_crash' (time) to the newest snapshot before each crash of
    the same model. rows: [{"session", "verdict"}]."""
    from crashdetector import report
    for r in rows:
        s = r["session"]
        if s.get("exit") not in ("crash", "killed", "unknown") and not s.get("open_failures"):
            continue
        when = ((r.get("verdict") or {}).get("crash_time") or s.get("end") or "")[:19]
        name = report.main_model_name(s).lower()
        if not when or not name:
            continue
        before = [x for x in snaps if x["model"].lower() == name and x["taken"] <= when]
        if before:
            best = max(before, key=lambda x: x["taken"])
            if when > best.get("before_crash", ""):
                best["before_crash"] = when
    return snaps


def human_size(n):
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return ("%d %s" % (n, unit)) if unit == "bytes" else ("%.1f %s" % (n, unit))
        n /= 1024.0
