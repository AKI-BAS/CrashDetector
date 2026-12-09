# -*- coding: utf-8 -*-
"""Old cloud model caches: find them, move them aside, and empty old backups.

PURE module: runs in IronPython 2.7 and CPython 3 (tests).

Revit keeps a local copy of every cloud model you ever opened in
%LOCALAPPDATA%\\Autodesk\\Revit\\Autodesk Revit <ver>\\CollaborationCache.
Copies of models you have not opened for weeks only take disk space.
Moving them uses the same backup as Reset Local Copy (nothing deleted, can be
undone with Shift+Click on Reset Local Copy). Only "Empty old backups"
deletes, and only folders inside CrashDetector's own cache-backup folder that
carry its manifest.
"""
from __future__ import print_function

import os
import shutil
import time

from crashdetector import cloudcache

STALE_DAYS = 60
BACKUP_DAYS = 14


def stale_caches(cached, names, open_guids, now=None, days=STALE_DAYS, sizes=None):
    """Cloud models whose local copy was not touched for `days`.
    cached: cloudcache.list_cached_models. names: {model_guid: name}.
    sizes(model_guid, project_guid) -> bytes of all its cache files.
    Returns [{model_guid, project_guid, name, age_days, size, path}] oldest first."""
    now = now if now is not None else time.time()
    out = []
    for c in cached:
        g = c["model_guid"]
        if g in open_guids:
            continue
        age = (now - (c.get("modified") or now)) / 86400.0
        if age < days:
            continue
        size = sizes(g, c["project_guid"]) if sizes else c.get("size", 0)
        out.append({"model_guid": g, "project_guid": c["project_guid"], "name": names.get(g) or g,
                    "age_days": int(age), "size": size, "path": c["path"]})
    out.sort(key=lambda e: e["age_days"], reverse=True)
    return out


def old_backups(backups, now=None, days=BACKUP_DAYS, mtime=os.path.getmtime):
    """Backup folders (from cloudcache.list_backups) older than `days`."""
    now = now if now is not None else time.time()
    out = []
    for folder, manifest in backups:
        try:
            age = (now - mtime(os.path.join(folder, cloudcache.MANIFEST))) / 86400.0
        except OSError:
            continue
        if age >= days:
            out.append({"folder": folder, "model": manifest.get("model", ""), "age_days": int(age)})
    return out


def folder_size(path):
    total = 0
    for d, _, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(d, f))
            except OSError:
                pass
    return total


def empty_backup(folder, backup_root, remover=shutil.rmtree):
    """Delete one backup folder. Only a direct child of backup_root that has
    CrashDetector's manifest, so nothing else can ever be deleted."""
    root = os.path.normcase(os.path.abspath(backup_root))
    f = os.path.normcase(os.path.abspath(folder))
    if os.path.dirname(f) != root:
        raise ValueError("Not a CrashDetector backup: %s" % folder)
    if not os.path.isfile(os.path.join(folder, cloudcache.MANIFEST)):
        raise ValueError("No CrashDetector manifest in %s" % folder)
    remover(folder)
