# -*- coding: utf-8 -*-
"""Startup Doctor: open the Startup Doctor window (tools\\StartupDoctor.vbs).
It runs outside Revit, so it also works for a version that won't start."""
import traceback

from pyrevit import forms

from crashdetector import doctor
from crashdetector.log import log

try:
    doctor.launch()
except:   # noqa: E722 - .NET errors too; never let the button take Revit down; show and log it
    log("Startup Doctor failed to open:\n" + traceback.format_exc())
    forms.alert("Could not open Startup Doctor. Double-click tools\\StartupDoctor.vbs in the CrashDetector "
                "folder instead. Details are in %LOCALAPPDATA%\\CrashDetector\\log.txt.")
