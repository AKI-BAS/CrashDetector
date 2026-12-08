# -*- coding: utf-8 -*-
import io
import json
import os
import shutil
import sys
import types

import pytest

from crashdetector import classify, cloudcache, journal, report

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, "fixtures", "journals")
BUTTON = os.path.join(HERE, "..", "CrashDetector.tab", "Crashes.panel",
                      "Reset Local Copy.pushbutton", "script.py")

P = "aaaaaaaa-0000-0000-0000-000000000001"     # project guid in fixture 0264
M = "aaaaaaaa-0000-0000-0000-000000000002"     # Model_04.rvt (host)
L = "aaaaaaaa-0000-0000-0000-000000000004"     # Model_06.rvt (link)
OTHER = "bbbbbbbb-0000-0000-0000-000000000009"


def write(path, text=u"x"):
    d = os.path.dirname(path)
    if not os.path.isdir(d):
        os.makedirs(d)
    with io.open(path, "w", encoding="utf-8") as f:
        f.write(text)


def make_cache(tmp_path, version="2025"):
    """Fake %LOCALAPPDATA% with a Collaboration Cache like a real one."""
    root = str(tmp_path / "Local")
    rv = os.path.join(root, "Autodesk", "Revit")
    proj = os.path.join(rv, "Autodesk Revit %s" % version, "CollaborationCache", "ADSKUSER1", P)
    write(os.path.join(proj, M + ".rvt"), u"local copy")
    write(os.path.join(proj, M + "_backup", "0_1.rws"), u"b")
    write(os.path.join(proj, "CentralCache", M + ".rvt"), u"central")
    write(os.path.join(proj, "LinkedModels", M + ".rvt"), u"as link")
    write(os.path.join(proj, "LinkedModels", "CentralCache", M + ".rvt"), u"link central")
    write(os.path.join(proj, OTHER + ".rvt"), u"someone else")
    write(os.path.join(proj, OTHER + "_backup", "1.rws"), u"b")
    write(os.path.join(proj, L + ".rvt"), u"link host copy")
    write(os.path.join(rv, "PacCache", M, "x", "1.rws"), u"pac")
    write(os.path.join(rv, "PacCache", OTHER, "1.rws"), u"pac other")
    return root, proj


def session_0264():
    return journal.parse_journal(os.path.join(FIX, "crash_view_link_2025", "journal.0264.txt"))


# ------------------------------------------------------------- identify

def test_parse_cloud_path():
    p = u"CLD:\\\\EMEA\\{%s}CloudProject1\\{%s}1234-ARK-Hús 1.rvt" % (P.upper(), M)
    info = cloudcache.parse_cloud_path(p)
    assert info["region"] == "EMEA"
    assert info["project_guid"] == P and info["model_guid"] == M
    assert info["name"] == u"1234-ARK-Hús 1.rvt"
    assert info["project_name"] == "CloudProject1"
    # extra folder level between project and model
    p2 = "CLD:\\\\EMEA\\{%s}CloudProject1\\1\\{%s}Model_11.rvt" % (P, M)
    assert cloudcache.parse_cloud_path(p2)["model_guid"] == M
    assert cloudcache.parse_cloud_path("I:\\Projects\\Model.rvt") is None
    assert cloudcache.parse_cloud_path(None) is None


def test_known_cloud_models_from_real_journal():
    models = cloudcache.known_cloud_models([session_0264()])
    host = [m for m in models if m["name"] == "Model_04.rvt"][0]
    assert host["model_guid"] == M and host["project_guid"] == P
    assert host["as_link"] is False and host["crashed"] == 1
    assert host["revit_version"] == "2025"
    links = [m for m in models if m["name"] == "Model_06.rvt"]
    assert links and links[0]["as_link"] is True and links[0]["crashed"] == 0


def test_corrupt_message_is_matched_by_name_across_sessions():
    good = session_0264()
    failed = {"id": "0300", "start": "2026-12-07T15:25:00", "end": "2026-12-07T15:26:00",
              "exit": "clean", "models": [], "tail": [],
              "events": [{"t": "2026-12-07T15:25:10", "kind": "dialog", "line": 50,
                          "text": "Data in file Model_04.rvt is corrupt and needs to be "
                                  "manually recovered."}]}
    models = cloudcache.known_cloud_models([good, failed])
    host = [m for m in models if m["name"] == "Model_04.rvt"][0]
    assert host["corrupt_seen"] == "2026-12-07T15:26:00"
    assert all(not m["corrupt_seen"] for m in models if m["name"] != "Model_04.rvt")


def failed_open():
    return journal.parse_journal(os.path.join(FIX, "open_failed_link_cache_2025",
                                              "journal.0277.txt"))


def test_failed_open_names_the_link_from_the_real_journal():
    s = failed_open()
    assert s["exit"] == "clean"
    f = s["open_failures"][-1]
    assert f["requested"] == "Model_08.rvt"
    assert f["suspect"] == "Model_09.rvt" and f["suspect_is_link"] is True
    assert f["suspect_guid"] in s["cloud_models"]
    assert [e["line"] for e in f["evidence"]] == [6413, 6427, 6522]
    assert "ArchiveException 105" in f["evidence"][1]["text"]


def test_failed_open_gets_a_verdict_and_report():
    s = failed_open()
    v = classify.classify(s)
    assert v["category"] == "corruption" and v["confidence"] == "high"
    assert "Model_09.rvt" in v["cause"] and "linked model" in v["cause"]
    assert "Reset Local Copy on Model_09.rvt" in v["fix"]
    assert all(e["line"] != 6831 for e in v["evidence"])   # no "clean exit" line
    rows = report.build_rows([s])
    assert "OPEN FAILED" in rows[0]["label"] and "Model_08.rvt" in rows[0]["label"]


def test_failed_open_marks_the_link_in_the_reset_list():
    models = cloudcache.known_cloud_models([failed_open()])
    bad = [m for m in models if m["corrupt_seen"]]
    assert [m["name"] for m in bad] == ["Model_09.rvt"]
    assert bad[0]["project_name"] == "CloudProject1"


def test_clean_session_without_failures_has_no_verdict():
    s = journal.parse_journal(os.path.join(FIX, "clean_saves_2025", "journal.0163.txt"))
    assert s["open_failures"] == [] and classify.classify(s) is None


# ------------------------------------------------------------- find

def test_find_cache_items_only_this_model(tmp_path):
    root, proj = make_cache(tmp_path)
    items = cloudcache.find_cache_items(root, "2025", M.upper(), P)
    kinds = sorted(i["kind"] for i in items)
    assert kinds == ["backup", "central", "link", "link", "local", "pac"]
    assert not any(OTHER in i["path"] for i in items)
    assert all(i["size"] > 0 for i in items)
    # wrong project: nothing in the cache folders (PacCache is per model)
    items = cloudcache.find_cache_items(root, "2025", M, "cccccccc-0000-0000-0000-000000000000")
    assert [i["kind"] for i in items] == ["pac"]
    assert cloudcache.find_cache_items(str(tmp_path / "none"), "2025", M) == []


def test_list_cached_models(tmp_path):
    root, proj = make_cache(tmp_path)
    guids = sorted(c["model_guid"] for c in cloudcache.list_cached_models(root, "2025"))
    assert guids == sorted([M, OTHER, L])


# ------------------------------------------------------------- move + undo

def test_reset_moves_everything_and_undo_puts_it_back(tmp_path):
    root, proj = make_cache(tmp_path)
    backup = str(tmp_path / "Local" / "CrashDetector" / "cache-backup")
    items = cloudcache.find_cache_items(root, "2025", M, P)
    folder, plan = cloudcache.plan_reset(items, root, backup, "Model_04.rvt")
    assert os.path.basename(folder).endswith(" Model_04.rvt")
    cloudcache.execute(folder, plan, {"name": "Model_04.rvt", "model_guid": M})
    for src, dest in plan:
        assert not os.path.exists(src) and os.path.exists(dest)
    # other models untouched
    assert os.path.exists(os.path.join(proj, OTHER + ".rvt"))
    assert os.path.exists(os.path.join(proj, OTHER + "_backup", "1.rws"))
    # backup keeps the cache layout and a manifest
    assert os.path.isfile(os.path.join(folder, "Autodesk Revit 2025", "CollaborationCache",
                                       "ADSKUSER1", P, M + ".rvt"))
    backups = cloudcache.list_backups(backup)
    assert len(backups) == 1 and backups[0][1]["model"]["name"] == "Model_04.rvt"

    cloudcache.undo(*backups[0])
    with io.open(os.path.join(proj, M + ".rvt"), encoding="utf-8") as f:
        assert f.read() == u"local copy"
    assert cloudcache.list_backups(backup) == []


def test_undo_refuses_to_overwrite_a_fresh_copy(tmp_path):
    root, proj = make_cache(tmp_path)
    backup = str(tmp_path / "bk")
    items = cloudcache.find_cache_items(root, "2025", M, P)
    folder, plan = cloudcache.plan_reset(items, root, backup, "Model_04.rvt")
    cloudcache.execute(folder, plan, {"name": "Model_04.rvt"})
    write(os.path.join(proj, M + ".rvt"), u"fresh download")
    with pytest.raises(ValueError):
        cloudcache.undo(*cloudcache.list_backups(backup)[0])
    with io.open(os.path.join(proj, M + ".rvt"), encoding="utf-8") as f:
        assert f.read() == u"fresh download"


def test_failed_move_rolls_back(tmp_path):
    root, proj = make_cache(tmp_path)
    items = cloudcache.find_cache_items(root, "2025", M, P)
    folder, plan = cloudcache.plan_reset(items, root, str(tmp_path / "bk"), "m")
    calls = []

    def mover(src, dest):
        if len(calls) == 2:
            raise IOError("file in use")
        cloudcache._move(src, dest)
        calls.append(src)
    with pytest.raises(IOError):
        cloudcache.execute(folder, plan, {"name": "m"}, mover=mover)
    for src, _ in plan:
        assert os.path.exists(src)
    assert not os.path.exists(os.path.join(folder, cloudcache.MANIFEST))


def test_plan_refuses_paths_outside_revit_cache(tmp_path):
    root, _ = make_cache(tmp_path)
    with pytest.raises(ValueError):
        cloudcache.plan_reset([{"path": str(tmp_path / "Model.rvt"), "kind": "local", "size": 1}],
                              root, str(tmp_path / "bk"), "m")


def test_plan_uses_new_folder_each_time(tmp_path):
    root, _ = make_cache(tmp_path)
    items = cloudcache.find_cache_items(root, "2025", M, P)
    f1, _ = cloudcache.plan_reset(items, root, str(tmp_path / "bk"), 'a:b*c', now=0)
    os.makedirs(f1)
    f2, _ = cloudcache.plan_reset(items, root, str(tmp_path / "bk"), 'a:b*c', now=0)
    assert f1 != f2 and ":" not in os.path.basename(f1)


def test_human_size():
    assert cloudcache.human_size(10) == "10 B"
    assert cloudcache.human_size(1536) == "1.5 KB"
    assert cloudcache.human_size(3 * 1024 ** 3) == "3.0 GB"


# ------------------------------------------------------------- button

class FakeProgress(object):
    def __init__(self, **kw):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def update_progress(self, value, max_value):
        pass


class FakeDoc(object):
    def __init__(self, guid):
        self.IsModelInCloud = True
        self._g = guid

    def GetCloudModelPath(self):
        g = self._g
        return types.SimpleNamespace(GetModelGUID=lambda: g)


def run_button(monkeypatch, tmp_path, shift, pick, answer=True, docs=()):
    root, proj = make_cache(tmp_path)
    jdir = os.path.join(root, "Autodesk", "Revit", "Autodesk Revit 2025", "Journals")
    os.makedirs(jdir)
    shutil.copy(os.path.join(FIX, "crash_view_link_2025", "journal.0264.txt"), jdir)
    monkeypatch.setenv("LOCALAPPDATA", root)
    alerts = []

    def alert(msg, **kw):
        alerts.append((msg, kw))
        return answer
    forms = types.ModuleType("pyrevit.forms")
    forms.alert = alert
    forms.ProgressBar = FakeProgress

    class SelectFromList(object):
        shown = []

        @staticmethod
        def show(items, **kw):
            SelectFromList.shown.append(items)
            return pick(items)
    forms.SelectFromList = SelectFromList
    pyrevit = types.ModuleType("pyrevit")
    pyrevit.forms = forms
    monkeypatch.setitem(sys.modules, "pyrevit", pyrevit)
    monkeypatch.setitem(sys.modules, "pyrevit.forms", forms)
    app = types.SimpleNamespace(VersionNumber="2025", Documents=list(docs),
                                RecordingJournalFilename="C:\\nope\\journal.9999.txt")
    g = {"__revit__": types.SimpleNamespace(Application=app),
         "__shiftclick__": shift, "__name__": "__main__"}
    with io.open(BUTTON, encoding="utf-8") as f:
        exec(compile(f.read(), BUTTON, "exec"), g)
    return root, proj, alerts, SelectFromList.shown


def pick_model_04(items):
    return [i for i in items if "Model_04.rvt" in i][0]


def test_button_lists_named_and_unknown_models(monkeypatch, tmp_path):
    root, proj, alerts, shown = run_button(monkeypatch, tmp_path, False, lambda items: None)
    labels = shown[0]
    assert any(l.startswith("Model_04.rvt  |  CloudProject1") for l in labels)
    assert any(l.startswith("Model bbbbbbbb  |  Name not in your journals") for l in labels)
    assert alerts == []


def test_button_resets_after_yes(monkeypatch, tmp_path):
    root, proj, alerts, shown = run_button(monkeypatch, tmp_path, False, pick_model_04)
    assert not os.path.exists(os.path.join(proj, M + ".rvt"))
    assert os.path.exists(os.path.join(proj, OTHER + ".rvt"))
    assert "MOVED (not deleted)" in alerts[0][1]["sub_msg"]
    assert alerts[-1][0].startswith("Done.")


def test_button_no_means_nothing_moves(monkeypatch, tmp_path):
    root, proj, alerts, shown = run_button(monkeypatch, tmp_path, False, pick_model_04,
                                           answer=False)
    assert os.path.exists(os.path.join(proj, M + ".rvt"))


def test_button_refuses_when_model_is_open(monkeypatch, tmp_path):
    root, proj, alerts, shown = run_button(monkeypatch, tmp_path, False, pick_model_04,
                                           docs=[FakeDoc(M.upper())])
    assert os.path.exists(os.path.join(proj, M + ".rvt"))
    assert "open in Revit right now" in alerts[0][0]


def test_button_shift_click_without_backups(monkeypatch, tmp_path):
    root, proj, alerts, shown = run_button(monkeypatch, tmp_path, True, lambda items: None)
    assert alerts[0][0] == "No resets to undo."
