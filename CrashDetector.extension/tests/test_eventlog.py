# -*- coding: utf-8 -*-
from datetime import datetime

from crashdetector import eventlog

APP_ERROR = (
    "Faulting application name: Revit.exe, version: 26.5.0.55, time stamp: 0x6890a1b2\r\n"
    "Faulting module name: nvwgf2umx.dll, version: 31.0.15.3699, time stamp: 0x64b0f1c2\r\n"
    "Exception code: 0xc0000005\r\n"
    "Fault offset: 0x00000000001a2b3c\r\n"
    "Faulting process id: 0x1f2c\r\n"
    "Faulting application path: C:\\Program Files\\Autodesk\\Revit 2026\\Revit.exe\r\n"
    "Faulting module path: C:\\Windows\\System32\\DriverStore\\nvwgf2umx.dll\r\n")

NET_ERROR = (
    "Application: Revit.exe\r\nCoreCLR Version: 10.0.1526.53008\r\n"
    "Description: The process was terminated due to an unhandled exception.\r\n"
    "Exception Info: System.NullReferenceException: Object reference not set\r\n"
    "   at SomeAddin.Startup.OnIdling(Object sender)\r\n")


def test_parse_app_error():
    ev = eventlog.parse_event(1000, "2026-12-07T13:14:55", APP_ERROR)
    assert ev["app"] == "Revit.exe"
    assert ev["module"] == "nvwgf2umx.dll"
    assert ev["module_version"] == "31.0.15.3699"
    assert ev["exception"] == "0xc0000005"
    assert ev["module_path"].endswith("nvwgf2umx.dll")


def test_parse_net_runtime():
    ev = eventlog.parse_event(1026, "2026-12-07T13:14:55", NET_ERROR)
    assert ev["exception"].startswith("System.NullReferenceException")
    assert "SomeAddin.Startup" in ev["text"]


def test_other_apps_are_ignored():
    msg = APP_ERROR.replace("Revit.exe,", "chrome.exe,")
    assert eventlog.parse_event(1000, "t", msg) is None


def test_window_and_xpath():
    start, end = eventlog.time_window("2026-12-07T13:14:53")
    assert start == datetime(2026, 12, 7, 13, 12, 53)
    assert end == datetime(2026, 12, 7, 13, 16, 53)
    xp = eventlog.build_xpath(start, end)
    assert "EventID=1000 or EventID=1026" in xp
    assert "@SystemTime>='2026-12-07T13:12:53.000Z'" in xp


def test_read_events_with_stand_in_reader():
    seen = []

    def reader(xpath):
        seen.append(xpath)
        return [(1000, "2026-12-07T13:14:55", APP_ERROR),
                (1000, "2026-12-07T13:15:00", APP_ERROR.replace("Revit.exe,", "Teams.exe,"))]

    out = eventlog.read_events("2026-12-07T13:14:53", reader=reader)
    assert [e["module"] for e in out] == ["nvwgf2umx.dll"]
    assert seen


def test_read_events_never_raises():
    def broken(xpath):
        raise RuntimeError("Event Log service not running")
    assert eventlog.read_events("2026-12-07T13:14:53", reader=broken) == []
    assert eventlog.read_events("not a time") == []
