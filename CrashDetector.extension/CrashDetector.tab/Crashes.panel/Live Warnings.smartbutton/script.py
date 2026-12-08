# -*- coding: utf-8 -*-
"""Turn live warnings on or off (blue bell = on). Turning them on also
refreshes the list of past culprits the warnings use."""
import os
import traceback

from pyrevit import forms, script

from crashdetector import cloudcache, report, watch
from crashdetector.log import app_dir, log


def __selfinit__(script_cmp, ui_button_cmp, __rvt__):
    """Show the right icon when Revit starts. Must be fast and never fail."""
    try:
        on = watch.load_settings(app_dir()).get("enabled", True)
        ui_button_cmp.set_icon(script_cmp.get_bundle_file("on.png" if on else "off.png"))
    except:   # noqa: E722
        pass
    return True


def refresh_index(app):
    paths = []
    for _, folder in report.journal_dirs(os.environ.get("LOCALAPPDATA", ""), [str(app.VersionNumber)]):
        paths.extend(report.list_journals(folder, 60))
    sessions = report.load_sessions(paths, cache_path=os.path.join(app_dir(), "cache", "sessions.json"),
                                    current=app.RecordingJournalFilename)
    watch.save_index(app_dir(), report.build_rows(sessions), cloudcache.known_cloud_models(sessions))


def main():
    app = __revit__.Application                  # noqa: F821 (pyRevit global)
    on = not watch.load_settings(app_dir()).get("enabled", True)
    watch.set_enabled(app_dir(), on)
    script.toggle_icon(on)
    if on:
        refresh_index(app)
    msg = ("Live warnings are on. You'll get a quiet notification for risky views, low memory "
           "and long gaps between syncs." if on else "Live warnings are off.")
    try:
        forms.toast(msg, title="CrashDetector", appid="CrashDetector")
    except Exception:   # noqa: BLE001
        forms.alert(msg)


if __name__ == "__main__":
    try:
        main()
    except:   # noqa: E722 - .NET errors too; never let the button take Revit down; show and log it
        log("Live Warnings failed:\n" + traceback.format_exc())
        forms.alert("Live Warnings hit an error. Details are in %LOCALAPPDATA%\\CrashDetector\\log.txt.")
