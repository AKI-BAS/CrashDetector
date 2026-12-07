# -*- coding: utf-8 -*-
"""Tests for crashdetector.journal against real (anonymised) Revit journals.

Fixtures in tests/fixtures/journals/<case>/journal.NNNN.txt came from
a real machine on 2026-12-07 and were run through tools/anonymise_journal.py.
"""
import io
import os
import shutil

import pytest

from crashdetector import journal

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, "fixtures", "journals")

VIEW_LINK = os.path.join(FIX, "crash_view_link_2025", "journal.0264.txt")
WORKSETS = os.path.join(FIX, "crash_enable_worksharing_2026", "journal.0007.txt")
STARTUP = os.path.join(FIX, "crash_startup_pyrevit_2026", "journal.0009.txt")
ALL = [VIEW_LINK, WORKSETS, STARTUP]

SESSION_KEYS = {"id", "journal_path", "revit_version", "revit_build", "user",
                "machine", "start", "end", "exit", "models", "addins",
                "events", "ram", "dump_files", "last_lines"}
EVENT_KINDS = {"command", "save", "sync", "open", "dialog", "error", "ram"}


@pytest.fixture(scope="module")
def sessions():
    return dict((p, journal.parse_journal(p, dump_files=[])) for p in ALL)


def kinds(session, kind):
    return [e for e in session["events"] if e["kind"] == kind]


# ------------------------------------------------------------- all journals

@pytest.mark.parametrize("path", ALL)
def test_session_shape(sessions, path):
    s = sessions[path]
    assert SESSION_KEYS <= set(s)
    assert s["id"] == os.path.splitext(os.path.basename(path))[0]
    assert s["exit"] in ("clean", "crash", "killed", "unknown")
    assert s["exit_evidence"], "every exit verdict carries evidence"
    for e in s["events"]:
        assert e["kind"] in EVENT_KINDS
        assert isinstance(e["line"], int)


@pytest.mark.parametrize("path", ALL)
def test_event_lines_point_at_the_journal(sessions, path):
    lines, _ = journal.read_lines(path)
    for e in sessions[path]["events"]:
        src = lines[e["line"] - 1]
        if "captureTryCrash" in e["text"]:
            assert "captureTryCrash" in src
        elif e["text"].startswith("start: ID_") or e["kind"] == "command":
            assert "Jrn." in src
        elif e["text"].startswith("done: "):
            assert "[Jrn.Content." in src


@pytest.mark.parametrize("path", ALL)
def test_times_are_iso_and_in_order(sessions, path):
    s = sessions[path]
    assert s["start"] <= s["end"]
    times = [e["t"] for e in s["events"] if e["t"]]
    assert times == sorted(times)
    assert all(len(t) == 19 and t[10] == "T" for t in times)


@pytest.mark.parametrize("path", ALL)
def test_last_lines_skip_noise(sessions, path):
    last = sessions[path]["last_lines"]
    assert 0 < len(last) <= journal.LAST_LINES
    assert not [l for l in last if "Delta VM" in l or "GUI Resource Usage" in l]


# ----------------------------------------- journal.0264: crash on a sheet

def test_view_link_header(sessions):
    s = sessions[VIEW_LINK]
    assert s["revit_version"] == "2025"
    assert s["revit_build"] == "25.5.0.57"
    assert s["user"] == "user4"
    assert s["machine"] == "HOST1"
    assert s["start"] == "2026-12-07T11:11:39"
    assert s["end"] == "2026-12-07T13:15:12"


def test_view_link_crash(sessions):
    s = sessions[VIEW_LINK]
    assert s["exit"] == "crash"
    assert [e["line"] for e in s["exit_evidence"]] == [13325, 13331]
    errors = [e for e in kinds(s, "error") if "System exception" in e["text"]]
    assert errors[0]["line"] == 13322
    assert "RvtLinkInstance" in errors[0]["text"]
    assert "LinearDimString" in errors[1]["text"]


def test_view_link_models(sessions):
    s = sessions[VIEW_LINK]
    main = [m for m in s["models"] if not m["link"]]
    links = [m for m in s["models"] if m["link"]]
    assert len(main) == 1 and len(links) == 3
    assert main[0]["name"] == "Model_04.rvt"
    assert main[0]["workshared"] is True
    assert main[0]["central"].startswith("CLD:")


def test_view_link_syncs(sessions):
    syncs = kinds(sessions[VIEW_LINK], "sync")
    started = [e for e in syncs if e["text"].startswith("start: ID_FILE_SAVE_TO_CENTRAL")]
    done = [e for e in syncs if e["text"] == "done: SyncWithCentral"]
    assert [e["t"] for e in started] == ["2026-12-07T11:32:38", "2026-12-07T13:13:16"]
    assert [e["line"] for e in done] == [10166, 13204]


def test_view_link_ram(sessions):
    ram = sessions[VIEW_LINK]["ram"]
    stats = [r for r in ram if r["total_mb"] == 65230]
    assert stats
    last = ram[-1]
    assert last["avail_mb"] == 38409 and last["used_mb"] == 1877


def test_view_link_addins(sessions):
    addins = sessions[VIEW_LINK]["addins"]
    names = [a["name"] for a in addins]
    assert "Dynamo For Revit" in names
    assert all(a["started"] for a in addins)
    adsk = [a for a in addins if a["vendor"].startswith("ADSK")]
    assert adsk and all(a["assembly"] for a in adsk)


# ------------------------- journal.0007: crash while enabling worksharing

def test_worksets_sequence(sessions):
    s = sessions[WORKSETS]
    assert s["revit_version"] == "2026"
    assert s["revit_build"] == "26.5.0.55"
    assert s["exit"] == "crash"
    assert s["exit_evidence"][0]["line"] == 2798
    tail = [(e["kind"], e["text"]) for e in s["events"]][-5:]
    assert tail == [
        ("save", "start: ID_REVIT_FILE_SAVE_AS (Save the active project with a new name)"),
        ("save", "done: SaveAs Model_04.rvt"),
        ("command", "ID_SETTINGS_PARTITIONS (Workset control)"),
        ("dialog", "Worksharing: OK"),
        ("error", "captureTryCrash 0xc0000005"),
    ]


def test_worksets_model_after_save_as(sessions):
    models = sessions[WORKSETS]["models"]
    assert len(models) == 1
    assert models[0]["path"] == "I:\\Projects\\Folder2\\Model_04.rvt"
    assert models[0]["workshared"] is False


def test_worksets_pyrevit_started(sessions):
    py = [a for a in sessions[WORKSETS]["addins"] if a["name"] == "PyRevitLoader"]
    assert py and py[0]["started"] is True


# ------------------------------ journal.0009: stops while pyRevit loads

def test_startup_without_dump_is_unknown(sessions):
    s = sessions[STARTUP]
    assert s["exit"] == "unknown"
    assert s["models"] == []
    assert "without a clean exit" in s["exit_evidence"][0]["text"]


def test_startup_with_dump_is_crash():
    s = journal.parse_journal(STARTUP, dump_files=["C:\\dumps\\minidump.dmp"])
    assert s["exit"] == "crash"
    assert "minidump.dmp" in s["exit_evidence"][0]["text"]


def test_startup_addin_still_loading(sessions):
    s = sessions[STARTUP]
    pending = [a for a in s["addins"] if not a["started"]]
    assert [a["name"] for a in pending] == ["PyRevitLoader"]
    assert "PyRevitLoader" in s["last_lines"][-1]


# ------------------------------------------------------------- encodings

def test_detect_encoding():
    assert journal.detect_encoding(u"abc".encode("utf-16")) == "utf-16"
    assert journal.detect_encoding(u"' abc\r\n".encode("utf-16-le")) == "utf-16-le"
    assert journal.detect_encoding(u"' h\xe6\xf0".encode("cp1252")) == "cp1252"
    assert journal.detect_encoding(u"' h\xe6\xf0".encode("utf-8")) == "utf-8"


def test_fixture_with_icelandic_text_is_cp1252():
    _, enc = journal.read_lines(VIEW_LINK)
    assert enc == "cp1252"


@pytest.mark.parametrize("enc", ["utf-16", "utf-16-le"])
def test_utf16_journal_parses_the_same(tmp_path, enc):
    lines, src_enc = journal.read_lines(WORKSETS)
    text = u"\r\n".join(lines)
    dst = tmp_path / "journal.0007.txt"
    with io.open(str(dst), "wb") as f:
        f.write(text.encode(enc))
    a = journal.parse_journal(WORKSETS, dump_files=[])
    b = journal.parse_journal(str(dst), dump_files=[])
    for key in ("exit", "models", "events", "addins", "ram", "start", "end"):
        assert a[key] == b[key], key


# ------------------------------------------------------- small synthetic

CLEAN = u"""' 0:< Initial VM: Avail 1 MB, Used 24 MB, Peak 24; RAM: Avail 30000 MB, Used 60 MB, Peak 24
'C 04-Dec-2026 09:12:03.451;  started recording journal file
' Build: 20260731_1210(x64)
' Release: 2026.5
  'E 04-Dec-2026 09:20:00.000;   0:<
  Jrn.Command "AccelKey"  , "Save the active project , ID_REVIT_FILE_SAVE"
  'E 04-Dec-2026 10:31:00.000;   0:<
  Jrn.Command "SystemMenu"  , "Quit the application; prompts to save projects , ID_APP_EXIT"
'C 04-Dec-2026 10:32:11.000;  finished recording journal file
"""


def test_clean_exit_synthetic():
    # Same end lines as the real clean journals (journal.0160, 0163, 0165).
    s = journal.parse_lines(CLEAN.splitlines(), "journal.0001")
    assert s["exit"] == "clean"
    assert s["exit_evidence"][0]["line"] == 9
    assert s["start"] == "2026-12-04T09:12:03"
    assert s["end"] == "2026-12-04T10:32:11"
    assert kinds(s, "save")[0]["text"].startswith("start: ID_REVIT_FILE_SAVE")


def test_exit_requested_but_no_end_marker():
    lines = CLEAN.splitlines()[:-1]
    s = journal.parse_lines(lines, "journal.0001")
    assert s["exit"] == "unknown"
    assert "Exit was requested at line 8" in s["exit_evidence"][0]["text"]


def test_empty_journal():
    s = journal.parse_lines([], "journal.0002")
    assert s["exit"] == "unknown" and s["start"] is None and s["events"] == []


def test_http_times_are_not_session_times():
    lines = [u"'C 07-Dec-2026 13:13:36.531;   0:< Notify Active View.",
             u"' 0:< 07-Dec-2026 01:13:36:684; GetFileAsync (HTTP): started"]
    s = journal.parse_lines(lines, "j")
    assert s["start"] == s["end"] == "2026-12-07T13:13:36"


def test_find_dump_files(tmp_path):
    jp = tmp_path / "journal.0042.txt"
    jp.write_text(u"x")
    (tmp_path / "journal.0042.dmp").write_text(u"x")
    (tmp_path / "journal.0042.txt.extra.zip").write_text(u"x")
    (tmp_path / "journal.0043.dmp").write_text(u"x")
    found = [os.path.basename(p) for p in journal.find_dump_files(str(jp))]
    assert found == ["journal.0042.dmp", "journal.0042.txt.extra.zip"]


# Hints only: shapes from web examples, not real journals.
WEB_CLEAN = u"""'C 07-Dec-2026 14:10:00.000;  started recording journal file
' 0:< ::1420:: Delta VM: Avail -2 -> 134132100 MB, Used 4120 MB
Jrn.Command "SystemMenu" , "Quit the application; prompts to save projects , ID_APP_EXIT"
' 0:< Do you want to save changes to Project1.rvt?
Jrn.Data "TaskDialogResult" , "Do you want to save changes to Project1.rvt?", "No", "IDNO"
' 0:< Closing document Project1.rvt
' 1:< Unloading add-ins...
'C 07-Dec-2026 14:15:22.104; 0:< finished recording journal file
"""

WEB_CRASH = u"""'C 07-Dec-2026 14:10:00.000;  started recording journal file
' 2:< DBG_WARN: Catch executed: line 1062 of E:\\Ship23.0.1\\UndoTransaction.cpp.
' 0:< captureTryCrash 0xc0000005
' 2:< Exception occurred during Revit crash protection. UI might be locked. Unsaved document changes might be lost.
' 0:< System exception in tweakGRepsInView
' 0:< for element 482910 of class Wall
' 0:< Dump file: C:\\Users\\User\\AppData\\Local\\Autodesk\\Revit\\Autodesk Revit 2024\\Journals\\journal.0142.0001.dmp
"""


def test_web_clean_example():
    s = journal.parse_lines(WEB_CLEAN.splitlines(), "journal.0141")
    assert s["exit"] == "clean"
    assert s["end"] == "2026-12-07T14:15:22"
    assert "No" in kinds(s, "dialog")[0]["text"]


def test_web_crash_example():
    s = journal.parse_lines(WEB_CRASH.splitlines(), "journal.0142")
    assert s["exit"] == "crash"
    assert s["dump_files"][0].endswith("journal.0142.0001.dmp")
    texts = [e["text"] for e in kinds(s, "error")]
    assert any("crash protection" in t for t in texts)
    assert any("class Wall" in t for t in texts)


# ------------------------------------------- batch 2: clean exits (real)

CLEAN_NO_MODEL = os.path.join(FIX, "clean_no_model_2025", "journal.0160.txt")
CLEAN_SAVES = os.path.join(FIX, "clean_saves_2025", "journal.0163.txt")
CLEAN_NEW = os.path.join(FIX, "clean_new_project_2025", "journal.0165.txt")
CRASH_RAM = os.path.join(FIX, "crash_low_ram_network_2025_abbrev", "journal.0022.txt")
CRASH_RAM2 = os.path.join(FIX, "crash_low_ram_network2_2025_abbrev", "journal.0067.txt")


@pytest.mark.parametrize("path", [CLEAN_NO_MODEL, CLEAN_SAVES, CLEAN_NEW])
def test_real_clean_exits(path):
    s = journal.parse_journal(path, dump_files=[])
    lines, _ = journal.read_lines(path)
    assert s["exit"] == "clean"
    assert s["exit_evidence"][0]["line"] == len(lines)
    assert "finished recording journal file" in lines[-1]
    assert "<-desktop ExitNativeInstance" in lines[-2]
    assert not [e for e in kinds(s, "error") if "captureTryCrash" in e["text"]]


def test_real_plain_saves():
    s = journal.parse_journal(CLEAN_SAVES, dump_files=[])
    saves = kinds(s, "save")
    assert saves[0]["text"].startswith("start: ID_REVIT_FILE_SAVE (")
    assert saves[1]["text"] == "done: Save"


@pytest.mark.parametrize("path", [CRASH_RAM, CRASH_RAM2])
def test_fatal_error_crash_low_ram(path):
    s = journal.parse_journal(path, dump_files=[])
    lines, _ = journal.read_lines(path)
    assert s["abbreviated"] is True
    assert s["revit_build"] == "25.2.0.38"
    assert s["exit"] == "crash"
    ev = [e["text"] for e in s["exit_evidence"]]
    assert "ExceptionCode=0xc0000005" in ev[0]
    assert "program terminated" in ev[-1]
    assert "program terminated" in lines[-1]
    dialogs = [e["text"] for e in kinds(s, "dialog")]
    assert dialogs[-1].startswith("Revit has experienced a fatal error")
    # 14 GB machine with under 1 GB free when it died
    stats = [r for r in s["ram"] if r["total_mb"] == 14188]
    assert stats and min(r["avail_mb"] for r in stats[-3:]) < 1500


def test_dump_name_next_to_journal(tmp_path):
    jp = tmp_path / "journal.0022.txt"
    jp.write_text(u"x")
    (tmp_path / "journal.0022.0001.dmp").write_text(u"x")
    (tmp_path / "journal.00221.0001.dmp").write_text(u"x")
    found = [os.path.basename(p) for p in journal.find_dump_files(str(jp))]
    assert found == ["journal.0022.0001.dmp"]
