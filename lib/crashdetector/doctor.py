# -*- coding: utf-8 -*-
"""Open the Startup Doctor window (tools\\StartupDoctor.vbs).

It runs outside Revit, so it keeps working when a Revit version will not
start at all. From inside Revit this only opens it; Revit never waits for it.
The .vbs starts the PowerShell window with no console showing.
"""
import os
import re
import subprocess

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))


def tool_path(root=ROOT):
    return os.path.join(root, "tools", "StartupDoctor.vbs")


def command(version=None, root=ROOT):
    """The command line that opens the window, Revit `version` picked."""
    cmd = ["wscript.exe", tool_path(root)]
    if version and re.match(r"^20\d\d$", str(version)):
        cmd.append(str(version))
    return cmd


def launch(version=None, popen=subprocess.Popen):
    path = tool_path()
    if not os.path.exists(path):
        raise IOError("Startup Doctor is missing: %s" % path)
    popen(command(version), cwd=os.path.dirname(path))
