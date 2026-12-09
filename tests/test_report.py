# -*- coding: utf-8 -*-
import os
import shutil
import sys
import types

import pytest

from crashdetector import report

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, "fixtures", "journals")
BUTTON = os.path.join(HERE, "..", "CrashDetector.tab", "Crashes.panel",
                      "Crash Report.pushbutton", "script.py")


def make_appdata(tmp_path):
    """A fake %LOCALAPPDATA% with Revit 2025 and 2026 journal folders."""
    root = tmp_path / "Local"
    copies = {
        "2025": [("crash_view_link_2025", "journal.0264.txt"),
                 ("clean_saves_2025", "journal.0163.txt"),
                 ("crash_low_ram_network_2025_abbrev", "journal.0022.txt")],
        "2026": [("crash_enable_worksharing_2026", "journal.0007.txt"),
                 ("crash_startup_pyrevit_2026", "journal.0009.txt")],
    }
    for ver, items in copies.items():
        d = root / "Autodesk" / "Revit" / ("Autodesk Revit %s" % ver) / "Journals"
        d.mkdir(parents=True)
        for case, name in items:
            shutil.copy(os.path.join(FIX, case, name), str(d / name))
        (d / "journal.0001.worker1.log").write_text(u"worker")
    (root / "Autodesk" / "Revit" / "Addins").mkdir()
    return str(root)


def test_journal_dirs(tmp_path):
    root = make_appdata(tmp_path)
    assert [v for v, _ in report.journal_dirs(root)] == ["2026", "2025"]
    assert [v for v, _ in report.journal_dirs(root, ["2025"])] == ["2025"]
    assert report.journal_dirs(str(tmp_path / "nothing")) == []


def test_list_journals_only_main_journals(tmp_path):
    root = make_appdata(tmp_path)
    folder = dict(report.journal_dirs(root))["2026"]
    names = [os.path.basename(p) for p in report.list_journals(folder)]
    assert sorted(names) == ["journal.0007.txt", "journal.0009.txt"]


def test_cache_and_running_session(tmp_path):
    root = make_appdata(tmp_path)
    folder = dict(report.journal_dirs(root))["2026"]
    paths = report.list_journals(folder)
    cache = str(tmp_path / "cache" / "sessions.json")
    current = [p for p in paths if p.endswith("0009.txt")][0]
    first = report.load_sessions(paths, cache_path=cache, current=current)
    assert os.path.exists(cache)
    by_id = dict((s["id"], s) for s in first)
    assert by_id["journal.0009"]["exit"] == "running"
    assert by_id["journal.0007"]["exit"] == "crash"
    again = report.load_sessions(paths, cache_path=cache)
    assert dict((s["id"], s["exit"]) for s in again) == {"journal.0007": "crash",
                                                         "journal.0009": "unknown"}


def test_broken_cache_is_ignored(tmp_path):
    cache = tmp_path / "sessions.json"
    cache.write_text(u"{not json")
    assert report.load_cache(str(cache)) == {}


def test_rows_and_report_text(tmp_path):
    root = make_appdata(tmp_path)
    paths = []
    for _, folder in report.journal_dirs(root):
        paths.extend(report.list_journals(folder))
    rows = report.build_rows(report.load_sessions(paths))
    labels = [r["label"] for r in rows]
    assert labels[0].startswith("2026-12-07 13:15")
    assert any("memory (high)" in l for l in labels)
    clean = [r for r in rows if r["session"]["exit"] == "clean"][0]
    assert clean["verdict"] is None
    assert "No crash in this session." in report.format_report(clean["session"], None)
    g = [r for r in rows if r["verdict"] and r["verdict"]["category"] == "graphics"][0]
    text = report.format_report(g["session"], g["verdict"])
    assert "### Graphics, medium confidence" in text
    assert "line 13322" in text and "RvtLinkInstance" in text
    assert "not proof" in text
    assert u"\u2014" not in text


# ------------------------------------------- the button, with stand-ins

class FakeApp(object):
    VersionNumber = "2026"

    def __init__(self, current):
        self.RecordingJournalFilename = current


class FakeOutput(object):
    def __init__(self):
        self.md = []

    def set_title(self, t):
        pass

    def print_md(self, text):
        self.md.append(text)


class FakeProgress(object):
    def __init__(self, **kw):
        self.calls = 0

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def update_progress(self, value, max_value):
        self.calls += 1


def install_fake_pyrevit(monkeypatch, pick):
    out = FakeOutput()
    alerts = []
    forms = types.ModuleType("pyrevit.forms")
    forms.alert = lambda msg, **kw: alerts.append(msg)
    forms.ProgressBar = FakeProgress

    class SelectFromList(object):
        shown = []

        @staticmethod
        def show(items, **kw):
            SelectFromList.shown.append(items)
            return pick(items)
    forms.SelectFromList = SelectFromList
    script = types.ModuleType("pyrevit.script")
    script.get_output = lambda: out
    pyrevit = types.ModuleType("pyrevit")
    pyrevit.forms, pyrevit.script = forms, script
    monkeypatch.setitem(sys.modules, "pyrevit", pyrevit)
    monkeypatch.setitem(sys.modules, "pyrevit.forms", forms)
    monkeypatch.setitem(sys.modules, "pyrevit.script", script)
    return out, alerts, SelectFromList


def run_button(monkeypatch, tmp_path, shift, pick):
    root = make_appdata(tmp_path)
    monkeypatch.setenv("LOCALAPPDATA", root)
    out, alerts, sel = install_fake_pyrevit(monkeypatch, pick)
    g = {"__revit__": types.SimpleNamespace(Application=FakeApp("C:\\nope\\journal.9999.txt")),
         "__shiftclick__": shift, "__name__": "__main__"}
    with open(BUTTON) as f:
        exec(compile(f.read(), BUTTON, "exec"), g)
    return out, alerts, sel


def test_button_shift_click_lists_this_version_and_shows_a_crash(monkeypatch, tmp_path):
    pick = lambda items: [i for i in items if "journal.0007" in i]
    out, alerts, sel = run_button(monkeypatch, tmp_path, True, pick)
    assert alerts == []
    assert all("Revit 2026" in i for i in sel.shown[0])
    assert "Sync / network, low confidence" in out.md[0]
    assert "line 2789" in out.md[0]
    assert os.path.exists(os.path.join(os.environ["LOCALAPPDATA"], "CrashDetector", "cache", "sessions.json"))


def test_button_lists_all_versions(monkeypatch, tmp_path):
    out, alerts, sel = run_button(monkeypatch, tmp_path, False, lambda items: None)
    assert any("Revit 2025" in i for i in sel.shown[0])
    assert any("Revit 2026" in i for i in sel.shown[0])
    assert out.md == []


def test_button_errors_are_caught_and_logged(monkeypatch, tmp_path):
    def boom(items):
        raise RuntimeError("UI broke")
    out, alerts, sel = run_button(monkeypatch, tmp_path, False, boom)
    assert alerts and "log.txt" in alerts[0]
    log = os.path.join(os.environ["LOCALAPPDATA"], "CrashDetector", "log.txt")
    assert "UI broke" in open(log).read()


# ------------------------------------------------------------- quick reading

def _fx(name):
    import glob
    return glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "journals", name, "*.txt"))[0]


def test_quick_check_skips_only_clean_untroubled_journals():
    from crashdetector import report as R
    s = R.quick_check(_fx("clean_saves_2025"))
    assert s and s["light"] and s["exit"] == "clean" and s["revit_version"] == "2025"
    assert s["start"] == "2026-11-02T22:06:19" and s["end"] == "2026-11-03T08:15:30"
    assert [m["name"] for m in s["models"]] == ["Model_05.rvt"]     # the name is kept
    assert s["user"] == "user2"
    for name in ("crash_view_link_2025", "crash_enable_worksharing_2026", "open_failed_link_cache_2025",
                 "crash_low_ram_network_2025_abbrev"):
        assert R.quick_check(_fx(name)) is None, name


def test_quick_and_full_agree_on_exit(tmp_path):
    import glob
    from crashdetector import report as R
    paths = sorted(glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "journals", "*", "*.txt")))
    cache = str(tmp_path / "c.json")
    quick = R.load_sessions(paths, cache_path=cache, quick=True)
    full = R.load_sessions(paths, cache_path=cache)          # light cache entries are not reused here
    assert [s["exit"] for s in quick] == [s["exit"] for s in full]
    assert [bool(s.get("open_failures")) for s in quick] == [bool(s.get("open_failures")) for s in full]
    assert any(s.get("light") for s in quick) and not any(s.get("light") for s in full)
    assert [[m["name"] for m in s["models"]] for s in quick] == [[m["name"] for m in s["models"]] for s in full]


def test_recent_journals_limit_and_age(tmp_path):
    import time
    from crashdetector import report as R
    folder = tmp_path / "Autodesk" / "Revit" / "Autodesk Revit 2025" / "Journals"
    folder.mkdir(parents=True)
    now = time.time()
    for i in range(30):
        p = folder / ("journal.%04d.txt" % i)
        p.write_text("x")
        os.utime(str(p), (now - i * 86400, now - i * 86400))
    got = R.recent_journals(str(tmp_path), ["2025"], "preflight", now=now)
    assert len(got) == 20 and got[0].endswith("journal.0000.txt")
    got = R.recent_journals(str(tmp_path), ["2025"], "report", now=now)
    assert len(got) == 15
    old = R.recent_journals(str(tmp_path), ["2025"], "dashboard", now=now + 200 * 86400)
    assert old == []


def test_recent_journals_keeps_every_version(tmp_path):
    import time
    from crashdetector import report as R
    now = time.time()
    for ver, n, age in (("2026", 30, 0), ("2025", 2, 5)):
        folder = tmp_path / "Autodesk" / "Revit" / ("Autodesk Revit " + ver) / "Journals"
        folder.mkdir(parents=True)
        for i in range(n):
            p = folder / ("journal.%04d.txt" % i)
            p.write_text("x")
            t = now - (age + i) * 86400 / 10.0
            os.utime(str(p), (t, t))
    got = R.recent_journals(str(tmp_path), None, "report", now=now)
    assert len(got) == 15
    assert sum("2025" in p for p in got) == 2      # the version used less still shows
