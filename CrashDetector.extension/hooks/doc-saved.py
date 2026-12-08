# -*- coding: utf-8 -*-
"""After a save: take a restore point (a background copy, Revit does not wait).

Everything is inside try: nothing here may ever raise into Revit.
The work and its safety guard are in crashdetector.hookutil.
"""
try:
    from pyrevit import EXEC_PARAMS
    from crashdetector import hookutil
    hookutil.restore_point(EXEC_PARAMS.event_args, "save")
except:   # noqa: E722
    pass
