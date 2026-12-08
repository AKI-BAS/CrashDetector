# -*- coding: utf-8 -*-
"""Live warning when a model with a bad record opens: points to the Pre-flight Check.

Everything is inside try: nothing here may ever raise into Revit.
The work and its safety guard are in crashdetector.hookutil.
"""
try:
    from pyrevit import EXEC_PARAMS
    from crashdetector import hookutil
    hookutil.doc_opened(EXEC_PARAMS.event_args)
except:   # noqa: E722
    pass
