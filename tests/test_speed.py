import os
import time

from crashdetector import addins, speed, tidy

# Shapes copied from real Revit 2025 journals (0160, 0164), names changed.
STARTUP = """' Build:   20250827_1515(x64)
' Release: 2025.4
'C 30-Oct-2026 12:11:40.000;   0:< start
' 0:< API_SUCCESS { Starting External DB Application: Bending Details DB, Class: BendingDetails.BendingDetails, Vendor : ADSK(), Assembly: C:\\Program Files\\Autodesk\\Revit 2025\\AddIns\\B.dll, }
  'E 30-Oct-2026 12:11:41.000;   0:<
' 0:< API_SUCCESS { Starting External Application: Pressure Loss Report, Class: P.App, Vendor : ADSK(https://x), Assembly: C:\\P.dll, }
' 0:< API_SUCCESS { Starting External Application: SheetTool, Class: S.App, Vendor : www.sheets.com(Sheets), Assembly: C:\\ProgramData\\Autodesk\\Revit\\Addins\\2025\\S\\S.dll, }
' 0:< API_SUCCESS { Starting External Application: PyRevitLoader, Class: PyRevitLoader.App, Vendor : eirannejad(), Assembly: C:\\py\\pyRevitLoader.dll, }
' 0:< API_SUCCESS { Starting External Application: KeynoteUIServer, Class: K.App, Vendor : ADSK(Autodesk, www.autodesk.com), Assembly: C:\\K.dll, }
'C 30-Oct-2026 12:12:21.000;  ->DesktopMFCApp::doStartupWarnings
""".splitlines()

REST = """  Jrn.Command "Ribbon"  , "Open an existing project , ID_REVIT_FILE_OPEN"
  '  3.764993      4:<<loadLinkedDocuments [2]
  ' 21.689422    2:<<FormOrAbandon::openFromModelPath [S:\\Jobs\\Tower.rvt]
      ' [Jrn.Activate] Rvt.Attr.DocumentExpression: "[Tower.rvt]" Rvt.Attr.ViewTitleExpression: Legend: Welcome
      ' [Jrn.ViewOpen] Rvt.Attr.ActiveViewType: VT_Legend Rvt.Attr.DetailLevel: Fine Rvt.Attr.HiddenLines: 1 , Rvt.Attr.TimeSpent_visitAllViews: 0.000000 , Rvt.Attr.TimeSpent_createNewCView: 5.093000 , Rvt.Attr.NumCalled_updateAllGReps: 2 , Rvt.Attr.TimeSpent_updateAllGReps: 0.114933
      '  1.252839!!!! 3:!!!BIG_GAP [Cloud]openOntoDesktop
    '  2.299218    2:<<[Cloud]openOntoDesktop
    ' [Jrn.Activate] Rvt.Attr.DocumentExpression: "[Tower.rvt]" Rvt.Attr.ViewTitleExpression: Sheet: A-101 - Level 1
      ' [Jrn.ViewOpen] Rvt.Attr.ActiveViewType: VT_Sheet Rvt.Attr.DetailLevel: Fine , Rvt.Attr.TimeSpent_createNewCView: 13.0 , Rvt.Attr.NumCalled_updateAllGReps: 1 , Rvt.Attr.TimeSpent_updateAllGReps: 0.43
  '  2.202371    2:<<doModal
  ' 17.259449   1:<<DesktopStorageLogic::onFileSaveToCentral Save to Central
  ' 24.196783    2:<<doModal
  ' 24.234626   1:<<DesktopStorageLogic::onFileSaveToCentral Save to Central
  ' 24.939960    2:<<getSaveFileName
  '  1.022028!!! 2:!!!BIG_GAP Save Document
  ' 71.034933   1:<<Save Document
' [Jrn.AddInManifest] Rvt.Attr.AddInManifest: Sheets.addin Rvt.Attr.AddInType: ExternalApplication Rvt.Attr.AddInName: SheetTool Rvt.Attr.AddInId: 1
""".splitlines()


def journal():
    return {"id": "journal.1", "startup": speed.startup(STARTUP), "events": speed.events(STARTUP + REST),
            "manifests": speed.manifests(REST)}


def test_startup_names_the_add_ins_in_the_slow_stretch():
    st = speed.startup(STARTUP)
    assert st["secs"] == 41.0
    top = st["stretches"][0]
    assert top["secs"] == 40.0
    assert top["addins"] == ["Pressure Loss Report", "SheetTool", "PyRevitLoader", "KeynoteUIServer"]
    by = dict((a["name"], a) for a in st["addins"])
    assert by["KeynoteUIServer"]["autodesk"] and not by["SheetTool"]["autodesk"]


def test_events_subtract_time_spent_in_dialogs():
    ev = speed.events(REST)
    opens = [e for e in ev if e["kind"] == "open"]
    assert opens[0]["model"] == "Tower.rvt" and opens[0]["links"] == 2
    assert opens[0]["load_secs"] == 21.7 and opens[0]["view_secs"] == 2.3 and opens[0]["secs"] == 24.0
    syncs = [e for e in ev if e["kind"] == "sync"]
    assert [s["secs"] for s in syncs] == [15.1]        # the second one was only its dialog
    saves = [e for e in ev if e["kind"] == "save"]
    assert [s["secs"] for s in saves] == [46.1]        # minus the Save As dialog
    views = [e for e in ev if e["kind"] == "view"]
    assert views[1]["view"] == "Sheet: A-101 - Level 1" and views[1]["secs"] == 13.43


def test_findings_order_and_actions():
    s = speed.summarize([journal(), journal()], model="Tower.rvt")
    cards = speed.findings(s, model="Tower.rvt", warnings=812)
    titles = [c["title"] for c in cards]
    assert titles[0].startswith("Save Tower.rvt")
    start = [c for c in cards if c["title"].startswith("Revit start-up")][0]
    assert start["status"] == "slow" and "SheetTool" in start["detail"]
    labels = [a["label"] for a in start["actions"]]
    assert labels == ["Switch off SheetTool"]          # never pyRevit, never Autodesk
    assert "pyRevit runs CrashDetector" in start["detail"]
    views = [c for c in cards if c["title"] == "Slowest views to open"][0]
    assert views["actions"][0] == {"id": "open_view", "label": "Open Sheet: A-101 - Level 1",
                                   "view": "Sheet: A-101 - Level 1"}
    assert any(c["title"] == "Warnings in Tower.rvt: 812" and c["status"] == "slow" for c in cards)
    res = speed.result(cards, "Tower.rvt", 2)
    assert res["headline"].endswith("slowing you down.") and res["label"] == "Speed check over 2 journals"
    for c in cards:
        for text in (c["title"], c["detail"], c["fix"]):
            assert u"\u2014" not in text


def test_read_journal_from_disk(tmp_path):
    p = tmp_path / "journal.0001.txt"
    p.write_bytes("\r\n".join(STARTUP + REST).encode("cp1252"))
    d = speed.read_journal(str(p))
    assert d["revit_version"] == "2025" and d["startup"]["secs"] == 41.0
    assert d["manifests"] == {"SheetTool": "Sheets.addin"}
    assert [e["kind"] for e in d["events"]].count("open") == 1
    got = speed.load([str(p)], cache_path=str(tmp_path / "speed.json"))
    again = speed.load([str(p)], cache_path=str(tmp_path / "speed.json"))
    assert got[0]["startup"] == again[0]["startup"]


def test_addin_switch_off_and_back(tmp_path):
    user = tmp_path / "Addins" / "2025"
    user.mkdir(parents=True)
    man = user / "Sheets.addin"
    man.write_text("<RevitAddIns><AddIn><Name>SheetTool</Name></AddIn><AddIn><Name>SheetDB</Name></AddIn></RevitAddIns>")
    found = addins.find("SheetTool", "Sheets.addin", "C:\\x\\S.dll", [str(user)])
    assert found["kind"] == "addin" and found["names"] == ["SheetTool", "SheetDB"]
    root = str(tmp_path / "off")
    e = addins.switch_off(found, root, "2025", "SheetTool", now="2026-12-09T10:00:00")
    assert not man.exists() and os.path.exists(e["to"])
    assert addins.load_record(root)[0]["from"] == str(man)
    addins.switch_on(e, root)
    assert man.exists() and addins.load_record(root) == []
    assert addins.find("Nope", None, "", [str(user)]) is None
    assert addins.bundle_of("C:\\Users\\a\\AppData\\Roaming\\Autodesk\\ApplicationPlugins\\Y.bundle\\Contents\\y.dll") \
        .endswith("Y.bundle")
    assert "administrator" in addins.why_not(IOError("[Errno 13] Permission denied: 'x'"))


def test_stale_caches_and_backups(tmp_path):
    now = time.time()
    cached = [{"model_guid": "a", "project_guid": "p", "path": "x", "modified": now - 90 * 86400, "size": 5},
              {"model_guid": "b", "project_guid": "p", "path": "y", "modified": now - 5 * 86400, "size": 5},
              {"model_guid": "c", "project_guid": "p", "path": "z", "modified": now - 200 * 86400, "size": 5}]
    st = tidy.stale_caches(cached, {"a": "Old.rvt"}, {"c"}, now=now)
    assert [e["name"] for e in st] == ["Old.rvt"] and st[0]["age_days"] == 90
    root = tmp_path / "cache-backup"
    keep = root / "20261201-1000 A"
    keep.mkdir(parents=True)
    (keep / "manifest.json").write_text("{}")
    olds = tidy.old_backups([(str(keep), {"model": "A"})], now=now + 30 * 86400)
    assert olds and olds[0]["model"] == "A"
    stranger = tmp_path / "elsewhere"
    stranger.mkdir()
    (stranger / "manifest.json").write_text("{}")
    try:
        tidy.empty_backup(str(stranger), str(root))
        assert False, "must refuse a folder outside the backup root"
    except ValueError:
        pass
    tidy.empty_backup(str(keep), str(root))
    assert not keep.exists()
    card = speed.cache_card(st, olds, lambda n: "%d B" % n, 60, 14)
    assert [a["id"] for a in card["actions"]] == ["caches_aside", "backups_empty"]
