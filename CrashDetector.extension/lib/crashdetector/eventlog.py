# -*- coding: utf-8 -*-
"""Windows Event Log lookup for a Revit crash.

Windows writes "Application Error" (event 1000) with the faulting module
when a program crashes, and ".NET Runtime" (event 1026) for an unhandled
.NET exception. CrashDetector looks for those within +-2 minutes of the crash.

The parsing and query building are pure and tested in CPython. read_events()
is the only part that needs Windows (.NET EventLogReader); it never raises:
if the log can't be read it returns an empty list and the verdict is made
from the journal alone.
"""
from __future__ import print_function

import re
from datetime import datetime, timedelta

WINDOW_MIN = 2
EVENT_IDS = (1000, 1026)

RE_FIELD = {
    "app": re.compile(r"Faulting application name: ([^,\r\n]+)"),
    "app_version": re.compile(r"Faulting application name: [^,]+, version: ([^,\r\n]+)"),
    "module": re.compile(r"Faulting module name: ([^,\r\n]+)"),
    "module_version": re.compile(r"Faulting module name: [^,]+, version: ([^,\r\n]+)"),
    "exception": re.compile(r"Exception code: (0x[0-9a-fA-F]+)"),
    "module_path": re.compile(r"Faulting module path: ([^\r\n]+)"),
}
RE_NET_APP = re.compile(r"^Application: ([^\r\n]+)", re.M)
RE_NET_EXC = re.compile(r"Exception Info: ([^\r\n]+)")


def parse_event(event_id, time_iso, message):
    """One event record -> dict, or None if it isn't about Revit."""
    message = message or ""
    ev = {"event_id": event_id, "time": time_iso, "text": message,
          "app": "", "module": "", "module_version": "", "exception": ""}
    if event_id == 1000:
        for key, rx in RE_FIELD.items():
            m = rx.search(message)
            if m:
                ev[key] = m.group(1).strip()
    else:
        m = RE_NET_APP.search(message)
        ev["app"] = m.group(1).strip() if m else ""
        m = RE_NET_EXC.search(message)
        ev["exception"] = m.group(1).strip() if m else ""
    if ev["app"].lower() != "revit.exe":
        return None
    return ev


def time_window(crash_local_iso, minutes=WINDOW_MIN):
    """(start, end) as local datetimes around the crash time."""
    t = datetime.strptime(crash_local_iso, "%Y-%m-%dT%H:%M:%S")
    return t - timedelta(minutes=minutes), t + timedelta(minutes=minutes)


def build_xpath(start_utc, end_utc, event_ids=EVENT_IDS):
    """XPath for EventLogQuery. Times must already be UTC datetimes."""
    ids = " or ".join("EventID=%d" % i for i in event_ids)
    fmt = "%Y-%m-%dT%H:%M:%S.000Z"
    return ("*[System[(%s) and TimeCreated[@SystemTime>='%s' and @SystemTime<='%s']]]"
            % (ids, start_utc.strftime(fmt), end_utc.strftime(fmt)))


def read_events(crash_local_iso, minutes=WINDOW_MIN, reader=None):
    """Revit side: Revit crash events near crash_local_iso (journal time,
    which is local time). `reader(xpath)` may be passed for tests; it must
    return [(event_id, time_iso, message)]. Never raises."""
    try:
        start, end = time_window(crash_local_iso, minutes)
        if reader is None:
            reader = _dotnet_reader
            start_utc, end_utc = _to_utc(start), _to_utc(end)
        else:
            start_utc, end_utc = start, end
        out = []
        for event_id, time_iso, message in reader(build_xpath(start_utc, end_utc)):
            ev = parse_event(event_id, time_iso, message)
            if ev:
                out.append(ev)
        return out
    except Exception:   # noqa: BLE001 - never break the report over the Event Log
        return []


def _to_utc(local_dt):
    from System import DateTime, DateTimeKind  # noqa: E402 (.NET, Revit only)
    d = DateTime(local_dt.year, local_dt.month, local_dt.day,
                 local_dt.hour, local_dt.minute, local_dt.second, DateTimeKind.Local)
    u = d.ToUniversalTime()
    return datetime(u.Year, u.Month, u.Day, u.Hour, u.Minute, u.Second)


def _dotnet_reader(xpath):
    import clr  # noqa: F401
    from System.Diagnostics.Eventing.Reader import EventLogQuery, EventLogReader, PathType
    query = EventLogQuery("Application", PathType.LogName, xpath)
    reader = EventLogReader(query)
    out = []
    try:
        rec = reader.ReadEvent()
        while rec is not None:
            try:
                t = rec.TimeCreated
                t_iso = t.ToString("yyyy-MM-ddTHH:mm:ss") if t is not None else ""
                out.append((int(rec.Id), t_iso, rec.FormatDescription() or ""))
            finally:
                rec.Dispose()
            rec = reader.ReadEvent()
    finally:
        reader.Dispose()
    return out
