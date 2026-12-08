# -*- coding: utf-8 -*-
"""Safety switches for everything that runs on its own inside Revit (hooks).

PURE module: runs in pyRevit's IronPython 2.7 and in CPython 3 (tests).

- Off switch: a file called OFF in %LOCALAPPDATA%\\CrashDetector, or
  "safe_mode": true in settings.json, turns every hook off at once.
- Breaker: a hook that fails 3 times, or is slow (over 0.5 s) 3 times, on
  the same day pauses itself until the next day and says so once.
"""
import io
import json
import os

LIMITS = {"max_errors": 3, "max_slow": 3, "slow_ms": 500}
NAMES = {"view-activated": "Live Warnings (view check)",
         "doc-opened": "Live Warnings (model check)",
         "doc-synced": "Live Warnings (sync clock)",
         "restore-points": "Restore points"}


def _path(app_dir):
    return os.path.join(app_dir, "cache", "guard.json")


def is_off(app_dir):
    """True when the user switched every hook off."""
    if os.path.exists(os.path.join(app_dir, "OFF")):
        return True
    try:
        with io.open(os.path.join(app_dir, "settings.json"), "r", encoding="utf-8") as f:
            return bool(json.load(f).get("safe_mode"))
    except (IOError, OSError, ValueError, AttributeError):
        return False


def load(app_dir):
    try:
        with io.open(_path(app_dir), "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (IOError, OSError, ValueError):
        return {}


def save(app_dir, data):
    try:
        p = _path(app_dir)
        if not os.path.isdir(os.path.dirname(p)):
            os.makedirs(os.path.dirname(p))
        text = json.dumps(data)
        if isinstance(text, bytes):
            text = text.decode("utf-8")
        with io.open(p, "w", encoding="utf-8") as f:
            f.write(text)
    except Exception:   # noqa: BLE001 - the guard itself must never raise
        pass


def _today(data, name, today):
    h = data.get(name)
    if not isinstance(h, dict) or h.get("day") != today:
        h = {"day": today, "errors": 0, "slow": 0, "paused": False}
        data[name] = h
    return h


def allowed(data, name, today):
    return not _today(data, name, today)["paused"]


def record(data, name, today, ok, ms, limits=None):
    """Count one run. Returns a message the first time the hook pauses."""
    lim = dict(LIMITS, **(limits or {}))
    h = _today(data, name, today)
    if not ok:
        h["errors"] += 1
    if ms is not None and ms > lim["slow_ms"]:
        h["slow"] += 1
    if h["paused"]:
        return None
    why = None
    if h["errors"] >= lim["max_errors"]:
        why = "it hit an error %d times today" % h["errors"]
    elif h["slow"] >= lim["max_slow"]:
        why = "it was slow %d times today" % h["slow"]
    if not why:
        return None
    h["paused"] = True
    return ("CrashDetector paused %s for today because %s. Revit is not affected. "
            "Details are in %%LOCALAPPDATA%%\\CrashDetector\\log.txt." % (NAMES.get(name, name), why))
