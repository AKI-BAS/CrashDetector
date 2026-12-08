# -*- coding: utf-8 -*-
"""After a sync: reset the sync clock for Live Warnings and take a restore point.

Everything is inside try: nothing here may ever raise into Revit.
The work and its safety guard are in crashdetector.hookutil.
"""
try:
    from pyrevit import EXEC_PARAMS
    from crashdetector import hookutil
    hookutil.doc_synced(EXEC_PARAMS.event_args)
except:   # noqa: E722
    pass
