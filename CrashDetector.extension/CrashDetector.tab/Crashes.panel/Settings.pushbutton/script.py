# -*- coding: utf-8 -*-
"""Settings: restore point limits, live warning thresholds, safe mode.
Fields, limits and saving live in crashdetector.options (pure, tested)."""
import os
import traceback

from pyrevit import forms

from crashdetector import options, snapshots
from crashdetector.log import app_dir, log


def usage(folder):
    snaps = snapshots.list_snapshots(folder)
    if not snaps:
        return "No restore points yet."
    models = len(set(s["folder"] for s in snaps))
    return "Restore points use %s now: %d cop%s of %d model%s." % (
        snapshots.human_size(sum(s["size"] for s in snaps)), len(snaps),
        "y" if len(snaps) == 1 else "ies", models, "" if models == 1 else "s")


def plain(folder):
    """Fallback when the window can't load: open settings.json in Notepad."""
    p = os.path.join(app_dir(), "settings.json")
    if not os.path.exists(p):
        options.save(app_dir(), {})
    forms.alert("The Settings window could not load, so settings.json opens in Notepad.\n\n%s" % usage(folder))
    os.startfile(p)


def main():
    folder = snapshots.load_settings(app_dir())["folder"]
    try:
        from crashdetector import ui
        win = ui.SettingsWindow(options, app_dir(), usage(folder), folder)
    except Exception:   # noqa: BLE001 - never leave the user with nothing
        log("Settings window failed, opening settings.json:\n" + traceback.format_exc())
        plain(folder)
        return
    win.show_dialog()


try:
    main()
except:   # noqa: E722 - .NET errors too; never let the button take Revit down; show and log it
    log("Settings failed:\n" + traceback.format_exc())
    forms.alert("Settings hit an error. Details are in %LOCALAPPDATA%\\CrashDetector\\log.txt.")
