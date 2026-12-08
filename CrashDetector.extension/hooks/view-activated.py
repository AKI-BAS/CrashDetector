# -*- coding: utf-8 -*-
"""Live warnings when a view opens: a view that crashed Revit before, low
memory, or a long time since the last sync. Must stay fast.

Everything is inside try: nothing here may ever raise into Revit.
The work and its safety guard are in crashdetector.hookutil.
"""
try:
    from pyrevit import EXEC_PARAMS
    from crashdetector import hookutil
    hookutil.view_activated(EXEC_PARAMS.event_args)
except:   # noqa: E722
    pass
