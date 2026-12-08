# -*- coding: utf-8 -*-
"""Live warnings while you work.

PURE module: runs in pyRevit's IronPython 2.7 and in CPython 3 (tests).

Revit hooks (CrashDetector.extension/hooks/) must return fast, so they never
read journals. The buttons that do read journals save a small index
(watch.json) of what went wrong before; the hooks only look things up in it
and decide, with throttling, whether to show a quiet Windows notification.
"""
from __future__ import print_function

import io
import json
import os
from datetime import datetime

from crashdetector import culprits, report

INDEX_VERSION = 1

SETTINGS = {
    "enabled": True,
    "ram_low_mb": 2048,         # warn below this much free memory
    "ram_low_pct": 10,
    "ram_every_min": 10,        # at most one memory warning per 10 minutes
    "sync_after_min": 60,       # nudge when a workshared model is not synced for this long
    "sync_every_min": 30,
}


# ------------------------------------------------------------- files

def _read(path, default):
    try:
        with io.open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (IOError, OSError, ValueError):
        return default


def _write(path, data):
    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    text = json.dumps(data, ensure_ascii=False)
    if isinstance(text, bytes):
        text = text.decode("utf-8")
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    if os.path.exists(path):
        os.remove(path)
    os.rename(tmp, path)


def paths(app_dir):
    return {"index": os.path.join(app_dir, "cache", "watch.json"),
            "state": os.path.join(app_dir, "cache", "watch-state.json"),
            "settings": os.path.join(app_dir, "settings.json")}


def load_settings(app_dir):
    s = dict(SETTINGS)
    s.update(_read(paths(app_dir)["settings"], {}).get("live_warnings", {}))
    return s


def set_enabled(app_dir, on):
    p = paths(app_dir)["settings"]
    data = _read(p, {})
    data.setdefault("live_warnings", {})["enabled"] = bool(on)
    _write(p, data)


# ------------------------------------------------------------- index

def build_index(rows, cloud_models):
    """What the hooks need, from parsed journal rows ({"session", "verdict"})."""
    models = {}
    for e in culprits.tally(rows):
        if e["kind"] not in ("element", "view") or not e.get("model"):
            continue
        m = models.setdefault(e["model"].lower(), {"views": {}, "elements": {}})
        bucket = m["views"] if e["kind"] == "view" else m["elements"]
        bucket[str(e["id"])] = {"count": e["count"], "failures": e["failures"],
                                "cls": e["cls"], "last": e["last"]}
    damaged = {}
    for m in cloud_models:
        if m.get("corrupt_seen"):
            damaged[(m.get("name") or "").lower()] = {"guid": m.get("model_guid", ""),
                                                      "name": m.get("name", ""),
                                                      "when": m["corrupt_seen"]}
    crashed = {}
    for r in rows:
        if culprits.failed(r["session"]) and r["session"].get("exit") != "running":
            name = report.main_model_name(r["session"]).lower()
            if name:
                crashed[name] = crashed.get(name, 0) + 1
    return {"version": INDEX_VERSION, "models": models, "damaged_links": damaged,
            "crashes": crashed}


def save_index(app_dir, rows, cloud_models):
    """Called by the buttons after they read journals. Never raises."""
    try:
        _write(paths(app_dir)["index"], build_index(rows, cloud_models))
    except Exception:   # noqa: BLE001 - live warnings are a bonus, never a blocker
        pass


def load_index(app_dir):
    data = _read(paths(app_dir)["index"], {})
    return data if data.get("version") == INDEX_VERSION else None


# ------------------------------------------------------------- decisions

def _minutes(a, b):
    try:
        fmt = "%Y-%m-%dT%H:%M:%S"
        return (datetime.strptime(b[:19], fmt) - datetime.strptime(a[:19], fmt)).total_seconds() / 60.0
    except (ValueError, TypeError):
        return None


def _due(state, key, now, every_min):
    last = state.get(key)
    if last:
        gone = _minutes(last, now)
        if gone is not None and gone < every_min:
            return False
    state[key] = now
    return True


def on_view(index, state, settings, model, view_id, now, ram=None, workshared=False):
    """Warnings when a view becomes active. Updates state (throttles, sync clock).

    Returns a list of short messages; usually empty."""
    msgs = []
    if not settings.get("enabled", True):
        return msgs
    key = (model or "").lower()
    if index and view_id is not None:
        v = (index.get("models", {}).get(key) or {}).get("views", {}).get(str(view_id))
        if v and _due(state, "view:%s:%s" % (key, view_id), now, 24 * 60):
            msgs.append("This view crashed Revit before (%d time%s). Sync or save first, "
                        "and close views you don't need while you work in it." % (
                            v["count"], "" if v["count"] == 1 else "s"))
    if callable(ram):                       # measure at most once a minute
        ram = ram() if _due(state, "ram_checked", now, 1) else None
    if ram and ram.get("total_mb"):
        free, pct = ram["free_mb"], 100.0 * ram["free_mb"] / ram["total_mb"]
        if (free < settings["ram_low_mb"] or pct < settings["ram_low_pct"]) and \
                _due(state, "ram", now, settings["ram_every_min"]):
            msgs.append("Memory is low: %.1f GB free. Close views, models and programs you "
                        "don't need. Low memory is a common cause of crashes." % (free / 1024.0))
    if workshared:
        synced = state.get("sync:" + key)
        if not synced:
            state["sync:" + key] = now
        else:
            gone = _minutes(synced, now)
            if gone is not None and gone >= settings["sync_after_min"] and \
                    _due(state, "nudge:" + key, now, settings["sync_every_min"]):
                msgs.append("%s has not been synced for %d minutes. Sync now, so a crash "
                            "costs you less work." % (model, int(gone)))
    return msgs


def on_synced(state, model, now):
    state["sync:" + (model or "").lower()] = now


def on_opened(index, state, settings, model, link_names, now):
    """One message when a model with a bad record is opened."""
    if not settings.get("enabled", True) or not index:
        return []
    key = (model or "").lower()
    state["sync:" + key] = now
    m = index.get("models", {}).get(key) or {}
    risky = len(m.get("views", {})) + len(m.get("elements", {}))
    damaged = [index["damaged_links"][n.lower()]["name"] for n in link_names
               if n.lower() in index.get("damaged_links", {})]
    crashes = index.get("crashes", {}).get(key, 0)
    parts = []
    if damaged:
        parts.append("a link whose copy on this PC failed to load (%s)" % ", ".join(damaged))
    if risky:
        parts.append("%d item%s that crashed Revit before" % (risky, "" if risky == 1 else "s"))
    if crashes >= 2 and not parts:
        parts.append("%d crashes in your recent journals" % crashes)
    if not parts:
        return []
    return ["%s has %s. Run the Pre-flight Check before you start." % (model, " and ".join(parts))]


def load_state(app_dir):
    return _read(paths(app_dir)["state"], {})


def save_state(app_dir, state):
    try:
        _write(paths(app_dir)["state"], state)
    except Exception:   # noqa: BLE001
        pass
