# -*- coding: utf-8 -*-
import os
import sys
import types

from crashdetector import classify, journal, report, resetflow, view

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, "fixtures", "journals")


def row(case, name):
    s = journal.parse_journal(os.path.join(FIX, case, name))
    v = classify.classify(s) if (s["exit"] != "clean" or s.get("open_failures")) else None
    return {"session": s, "verdict": v, "label": report.row_label(s, v)}


def test_failed_open_of_a_link():
    r = row("open_failed_link_cache_2025", "journal.0277.txt")
    d = view.detail(r)
    assert d["headline"] == "Model_08.rvt would not open."
    assert d["headline_grey"] == "The link is damaged, not your model."
    assert d["art"]["kind"] == "twin"
    assert d["art"]["link"] == "Model_09.rvt (link)"
    assert d["actions"][0]["id"] == "reset"
    assert d["actions"][0]["label"] == "Reset local copy of Model_09.rvt"
    assert d["actions"][0]["target_guid"]
    assert d["confidence"] == "High"
    assert [e[0] for e in d["evidence"]] == ["line 6413", "line 6427", "line 6522"]
    assert d["evidence"][1][1].startswith("DBG_INFO: An ArchiveException 105")
    assert any("rebuilt the link Model_09.rvt" in t for _, t in d["happened"])
    assert d["happened"][0][1].startswith("Revit 2025 started")
    c = view.card(r)
    assert (c["title"], c["status"], c["kind"]) == ("Model_08.rvt", "Open failed", "bad")


def test_crash_and_clean_and_memory():
    d = view.detail(row("crash_view_link_2025", "journal.0264.txt"))
    assert d["headline"] == "Model_04.rvt crashed."
    assert d["headline_grey"] == "Revit failed while drawing a view."
    assert d["art"]["kind"] == "broken"
    assert d["happened"][-1][1] == "Revit stopped."
    assert d["evidence"][1] == ("line 13325", "captureTryCrash 0xc0000005")
    d = view.detail(row("crash_low_ram_network_2025_abbrev", "journal.0022.txt"))
    assert d["headline"] == "Revit crashed."
    assert d["headline_grey"] == "The computer ran out of memory."
    d = view.detail(row("clean_saves_2025", "journal.0163.txt"))
    assert d["headline"].endswith("closed normally.")
    assert d["art"]["kind"] == "ok" and d["todo"] == [] and d["evidence"] == []
    assert [a["id"] for a in d["actions"]] == ["journal", "folder", "copy"]


def test_text_helpers():
    assert view.nice_time("2026-12-07T15:38:20") == "7 Dec 2026 at 15:38"
    assert view.nice_time("2026-12-07T15:38:20", with_date=False) == "15:38:20"
    assert view.short_date("2026-12-07T15:38:20") == "7 Dec, 15:38"
    assert view.clean_line("C 07-Dec-2026 15:38:53.484;   0:< openDocumentFileForUI: x") == \
        "openDocumentFileForUI: x"
    assert view.sentences("Close Revit. Then open it again.") == ["Close Revit.", "Then open it again."]
    t = view.plain_text(row("open_failed_link_cache_2025", "journal.0277.txt"))
    assert "Likely cause:" in t and "line 6522" in t and u"\u2014" not in t


def test_no_em_dashes_in_window_wording():
    for name in ("view.py", os.path.join("ui", "__init__.py"), "resetflow.py"):
        path = os.path.join(HERE, "..", "lib", "crashdetector", name)
        with open(path, encoding="utf-8") as f:
            assert u"\u2014" not in f.read(), name


def test_report_button_uses_the_window(monkeypatch, tmp_path):
    from test_report import make_appdata, install_fake_pyrevit, FakeApp, BUTTON
    root = make_appdata(tmp_path)
    monkeypatch.setenv("LOCALAPPDATA", root)
    out, alerts, sel = install_fake_pyrevit(monkeypatch, lambda items: None)
    shown = []

    class FakeWindow(object):
        def __init__(self, rows, enrich=None, on_action=None, foot=""):
            shown.append((rows, enrich, foot))

        def show_dialog(self):
            pass
    ui = types.ModuleType("crashdetector.ui")
    ui.ReportWindow = FakeWindow
    monkeypatch.setitem(sys.modules, "crashdetector.ui", ui)
    import crashdetector
    monkeypatch.setattr(crashdetector, "ui", ui, raising=False)
    g = {"__revit__": types.SimpleNamespace(Application=FakeApp("C:\\nope\\journal.9999.txt")),
         "__shiftclick__": False, "__name__": "__main__"}
    with open(BUTTON) as f:
        exec(compile(f.read(), BUTTON, "exec"), g)
    assert alerts == [] and sel.shown == []
    rows, enrich, foot = shown[0]
    assert set(r["session"]["revit_version"] for r in rows) == {"2025", "2026"}
    crash = [r for r in rows if r["verdict"]][0]
    assert enrich(crash)["verdict"]["category"]
    assert "Shift+Click" in foot
    assert os.path.exists(os.path.join(root, "CrashDetector", "cache", "watch.json"))


def test_restore_card():
    c = view.restore_card({"taken": "2026-12-07T15:38:20", "kind": "sync", "size": 3 * 1024 ** 2,
                           "model": "A.rvt", "source": "crashdetector",
                           "before_crash": "2026-12-07T16:01:00"})
    assert c["title"] == "7 Dec 2026 at 15:38"
    assert c["sub"] == "Taken after a sync  |  3.0 MB"
    assert c["badge"] == "Last copy before the crash at 7 Dec, 16:01"
    assert "Revit's own" in view.restore_card({"source": "revit_backup", "taken": "2026-12-07T15:38:20"})["sub"]
