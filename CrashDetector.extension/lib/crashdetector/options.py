# -*- coding: utf-8 -*-
"""The Settings window's fields: labels, limits, load and save.

PURE module: runs in pyRevit's IronPython 2.7 and in CPython 3 (tests).
Everything is stored in %LOCALAPPDATA%\\CrashDetector\\settings.json.
"""
from crashdetector import snapshots, watch

# (section, key, label, help, kind, low, high)
FIELDS = [
    ("restore_points", "enabled", "Take restore points",
     "A copy of the model after you save or sync.", "bool", None, None),
    ("restore_points", "keep_per_model", "Copies to keep per model",
     "Older ones are removed first.", "int", 1, 50),
    ("restore_points", "max_total_gb", "Most space in total (GB)",
     "For all models together.", "float", 0.5, 500),
    ("restore_points", "max_disk_pct", "Most share of free disk space (%)",
     "Keeps a nearly full disk from filling up.", "int", 1, 50),
    ("restore_points", "max_age_days", "Remove copies older than (days)",
     "The newest copy of each model always stays.", "int", 1, 365),
    ("restore_points", "min_minutes", "Minutes between copies",
     "So big models are not copied on every save.", "int", 1, 240),
    ("live_warnings", "enabled", "Live warnings",
     "Quiet notifications for risky views, low memory and long gaps between syncs.", "bool", None, None),
    ("live_warnings", "ram_low_mb", "Warn when free memory is below (MB)",
     "", "int", 256, 65536),
    ("live_warnings", "sync_after_min", "Remind me to sync after (minutes)",
     "", "int", 10, 480),
    ("", "safe_mode", "Pause all background features",
     "Restore points and live warnings stop. The buttons still work.", "bool", None, None),
]

SECTIONS = [("restore_points", "Restore points"), ("live_warnings", "Live warnings"), ("", "Safety")]


def defaults():
    d = {"restore_points": dict(snapshots.SETTINGS), "live_warnings": dict(watch.SETTINGS), "": {"safe_mode": False}}
    d["restore_points"].pop("folder", None)
    return d


def load(app_dir):
    """Current values for every field: {(section, key): value}."""
    data = watch._read(watch.paths(app_dir)["settings"], {})
    if not isinstance(data, dict):
        data = {}
    base = defaults()
    out = {}
    for sec, key, _, _, _, _, _ in FIELDS:
        stored = data.get(sec, {}) if sec else data
        value = stored.get(key, base[sec].get(key)) if isinstance(stored, dict) else base[sec].get(key)
        out[(sec, key)] = value
    return out


def parse(texts):
    """texts: {(section, key): str or bool} from the window.
    Returns (values, errors). errors: {(section, key): message}."""
    values, errors = {}, {}
    for sec, key, label, _, kind, low, high in FIELDS:
        raw = texts.get((sec, key))
        if raw is None:
            continue
        if kind == "bool":
            values[(sec, key)] = bool(raw)
            continue
        try:
            n = float(str(raw).strip().replace(",", "."))
        except ValueError:
            errors[(sec, key)] = "Type a number."
            continue
        if n < low or n > high:
            errors[(sec, key)] = "Between %s and %s." % (_num(low), _num(high))
            continue
        values[(sec, key)] = int(round(n)) if kind == "int" else n
    return values, errors


def _num(n):
    return ("%d" % n) if float(n) == int(n) else ("%s" % n)


def save(app_dir, values):
    """Merge values into settings.json; other keys there are kept."""
    p = watch.paths(app_dir)["settings"]
    data = watch._read(p, {})
    if not isinstance(data, dict):
        data = {}
    for (sec, key), v in values.items():
        if sec:
            if not isinstance(data.get(sec), dict):
                data[sec] = {}
            data[sec][key] = v
        else:
            data[key] = v
    watch._write(p, data)
    return data


def text(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, float) and value == int(value):
        return "%d" % value
    return "%s" % value
