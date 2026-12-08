# -*- coding: utf-8 -*-
import os

from crashdetector import classify, cloudcache, journal, watch

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, "fixtures", "journals")


def rows(*cases):
    out = []
    for case, name in cases:
        s = journal.parse_journal(os.path.join(FIX, case, name))
        out.append({"session": s, "verdict": classify.classify(s)})
    return out


R = rows(("crash_view_link_2025", "journal.0264.txt"), ("open_failed_link_cache_2025", "journal.0277.txt"))
SET = dict(watch.SETTINGS)


def index():
    return watch.build_index(R, cloudcache.known_cloud_models([r["session"] for r in R]))


def test_index_has_views_links_and_crash_counts(tmp_path):
    ix = index()
    assert "8129245" in ix["models"]["model_04.rvt"]["views"]
    assert "7697868" in ix["models"]["model_04.rvt"]["elements"]
    assert ix["damaged_links"]["model_09.rvt"]["name"] == "Model_09.rvt"
    assert ix["crashes"]["model_04.rvt"] == 1
    watch.save_index(str(tmp_path), R, [])
    assert watch.load_index(str(tmp_path))["version"] == watch.INDEX_VERSION


def test_risky_view_warns_once_a_day():
    st = {}
    m = watch.on_view(index(), st, SET, "Model_04.rvt", 8129245, "2026-12-08T09:00:00")
    assert len(m) == 1 and m[0].startswith("This view crashed Revit before (1 time)")
    assert watch.on_view(index(), st, SET, "Model_04.rvt", 8129245, "2026-12-08T11:00:00") == []
    assert watch.on_view(index(), st, SET, "Model_04.rvt", 1, "2026-12-08T11:00:00") == []
    assert watch.on_view(index(), {}, SET, "Other.rvt", 8129245, "2026-12-08T11:00:00") == []


def test_memory_warning_is_throttled():
    st = {}
    low = {"free_mb": 1200, "total_mb": 16384}
    assert watch.on_view(None, st, SET, "M.rvt", 1, "2026-12-08T09:00:00", ram=low)[0].startswith("Memory is low: 1.2 GB")
    assert watch.on_view(None, st, SET, "M.rvt", 1, "2026-12-08T09:05:00", ram=low) == []
    assert len(watch.on_view(None, st, SET, "M.rvt", 1, "2026-12-08T09:11:00", ram=low)) == 1
    assert watch.on_view(None, {}, SET, "M.rvt", 1, "2026-12-08T09:00:00",
                         ram={"free_mb": 9000, "total_mb": 16384}) == []


def test_sync_nudge():
    st = {}
    assert watch.on_opened(None, st, SET, "M.rvt", [], "2026-12-08T09:00:00") == []
    assert watch.on_view(None, st, SET, "M.rvt", 1, "2026-12-08T09:30:00", workshared=True) == []
    m = watch.on_view(None, st, SET, "M.rvt", 1, "2026-12-08T09:00:00", workshared=True)
    assert m == []
    st = {"sync:m.rvt": "2026-12-08T09:00:00"}
    m = watch.on_view(None, st, SET, "M.rvt", 1, "2026-12-08T10:15:00", workshared=True)
    assert m == ["M.rvt has not been synced for 75 minutes. Sync now, so a crash costs you less work."]
    assert watch.on_view(None, st, SET, "M.rvt", 1, "2026-12-08T10:20:00", workshared=True) == []
    watch.on_synced(st, "M.rvt", "2026-12-08T10:21:00")
    assert watch.on_view(None, st, SET, "M.rvt", 1, "2026-12-08T11:00:00", workshared=True) == []


def test_open_message_and_off_switch(tmp_path):
    m = watch.on_opened(index(), {}, SET, "Model_08.rvt", ["Model_09.rvt"], "2026-12-08T09:00:00")
    assert m == ["Model_08.rvt has a link whose copy on this PC failed to load (Model_09.rvt). "
                 "Run the Pre-flight Check before you start."]
    m = watch.on_opened(index(), {}, SET, "Model_04.rvt", [], "2026-12-08T09:00:00")
    assert "4 items that crashed Revit before" in m[0]
    d = str(tmp_path)
    watch.set_enabled(d, False)
    off = watch.load_settings(d)
    assert off["enabled"] is False and off["ram_low_mb"] == 2048
    assert watch.on_opened(index(), {}, off, "Model_08.rvt", ["Model_09.rvt"], "x") == []
    assert watch.on_view(index(), {}, off, "Model_04.rvt", 8129245, "2026-12-08T09:00:00",
                         ram={"free_mb": 10, "total_mb": 100}) == []


def test_ram_measured_at_most_once_a_minute():
    calls = []

    def ram():
        calls.append(1)
        return {"free_mb": 9000, "total_mb": 16384}
    st = {}
    for t in ("09:00:00", "09:00:20", "09:00:50", "09:01:00"):
        watch.on_view(None, st, SET, "M.rvt", 1, "2026-12-08T" + t, ram=ram)
    assert len(calls) == 2
