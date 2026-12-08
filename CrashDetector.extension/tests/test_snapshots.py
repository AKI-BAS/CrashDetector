import os

from crashdetector import snapshots as S


def touch(path, size=10, data=None):
    d = os.path.dirname(path)
    if not os.path.isdir(d):
        os.makedirs(d)
    with open(path, "wb") as f:
        f.write(data if data is not None else b"x" * size)
    return path


def snap(folder, model, when, kind="save", size=10, session="journal.0001", data=None):
    return touch(os.path.join(folder, S.snapshot_name(model, when, session, kind)), size, data)


def test_names_round_trip():
    n = S.snapshot_name("My Tower v2.rvt", "2026-12-07T14:05:09", "journal.0276", "sync")
    assert n == "My_Tower_v2_20261207-140509_journal.0276_sync.rvt"
    m = S.RE_SNAP.match(n)
    assert m.group("session") == "journal.0276" and m.group("kind") == "sync"
    assert S.unstamp(m.group("stamp")) == "2026-12-07T14:05:09"


def test_model_key_is_stable_and_case_blind():
    assert S.model_key("C:\\Proj\\A.rvt") == S.model_key("c:/proj/a.rvt")
    assert S.model_key("a") != S.model_key("b")


def test_list_and_source(tmp_path):
    root = str(tmp_path)
    f = S.model_folder(root, "A.rvt", "c:/a.rvt")
    S.write_source(f, {"model": "A.rvt", "origin": "c:/a.rvt", "restore_dir": "c:/"})
    snap(f, "A.rvt", "2026-12-07T10:00:00")
    snap(f, "A.rvt", "2026-12-07T11:00:00", kind="sync")
    touch(os.path.join(f, "notes.txt"))
    out = S.list_snapshots(root)
    assert [s["taken"][11:13] for s in out] == ["11", "10"]
    assert out[0]["kind"] == "sync" and out[0]["model"] == "A.rvt"


def test_due_respects_interval_and_partials(tmp_path):
    f = str(tmp_path / "A_x")
    assert S.due(f, "2026-12-07T10:00:00", 15)
    p = snap(f, "A.rvt", "2026-12-07T10:00:00")
    assert not S.due(f, "2026-12-07T10:10:00", 15)
    assert S.due(f, "2026-12-07T10:15:00", 15)
    os.rename(p, p + S.PARTIAL)             # a copy still running counts too
    assert not S.due(f, "2026-12-07T10:10:00", 15)


def test_cleanup_keeps_newest_per_model(tmp_path):
    root = str(tmp_path)
    f = S.model_folder(root, "A.rvt", "a")
    for h in range(10, 15):
        snap(f, "A.rvt", "2026-12-07T%02d:00:00" % h)
    plan = S.cleanup_plan(root, 3, 10 ** 9)
    assert sorted(os.path.basename(p)[11:13] for p in plan) == ["10", "11"]


def test_cleanup_total_size_drops_oldest_first(tmp_path):
    root = str(tmp_path)
    a = S.model_folder(root, "A.rvt", "a")
    b = S.model_folder(root, "B.rvt", "b")
    snap(a, "A.rvt", "2026-12-07T09:00:00", size=100)
    snap(b, "B.rvt", "2026-12-07T10:00:00", size=100)
    snap(a, "A.rvt", "2026-12-07T11:00:00", size=100)
    plan = S.cleanup_plan(root, 10, 250)
    assert [os.path.basename(p) for p in plan] == ["A_20261207-090000_journal.0001_save.rvt"]


def test_cleanup_never_touches_other_files(tmp_path):
    root = str(tmp_path / "snaps")
    f = S.model_folder(root, "A.rvt", "a")
    for h in range(10, 14):
        snap(f, "A.rvt", "2026-12-07T%02d:00:00" % h)
    touch(os.path.join(f, "A.rvt"))                     # a real model that ended up here
    touch(os.path.join(f, "A.0001.rvt"))
    outside = snap(str(tmp_path / "elsewhere"), "A.rvt", "2026-12-07T01:00:00")
    plan = S.cleanup_plan(root, 1, 0)
    names = [os.path.basename(p) for p in plan]
    assert "A.rvt" not in names and "A.0001.rvt" not in names
    assert outside not in plan
    assert all(S.RE_SNAP.match(n) for n in names)
    # apply refuses paths outside root even if asked
    removed = []
    S.apply_cleanup(root, [outside, os.path.join(f, "A.rvt")][:1], remover=removed.append)
    assert removed == []


def test_cleanup_old_partials(tmp_path):
    root = str(tmp_path)
    f = S.model_folder(root, "A.rvt", "a")
    old = snap(f, "A.rvt", "2026-12-05T10:00:00")
    os.rename(old, old + S.PARTIAL)
    new = snap(f, "A.rvt", "2026-12-07T09:00:00")
    os.rename(new, new + S.PARTIAL)
    plan = S.cleanup_plan(root, 10, 10 ** 9, now="2026-12-07T10:00:00")
    assert plan == [old + S.PARTIAL]


def test_restore_never_overwrites(tmp_path):
    src = snap(str(tmp_path / "s"), "A.rvt", "2026-12-07T10:00:00", data=b"snapshot")
    dest = str(tmp_path / "proj")
    model = touch(os.path.join(dest, "A.rvt"), data=b"original")
    s = {"model": "A.rvt", "path": src}
    p1 = S.restore(s, dest, "2026-12-07T15:30:00")
    p2 = S.restore(s, dest, "2026-12-07T15:30:00")
    assert os.path.basename(p1) == "A_RESTORED_20261207-1530.rvt"
    assert os.path.basename(p2) == "A_RESTORED_20261207-1530_2.rvt"
    assert open(model, "rb").read() == b"original"
    assert open(p1, "rb").read() == b"snapshot"


def test_restore_folder(tmp_path):
    assert S.restore_folder({"restore_dir": str(tmp_path)}, "D") == str(tmp_path)
    assert S.restore_folder({"restore_dir": ""}, "D") == os.path.join("D", "CrashDetector Restored")


def test_copy_command_uses_partial():
    cmd = S.copy_command("C:\\a.rvt", "D:\\s\\a_x.rvt")
    assert cmd[0] == "cmd.exe" and '"D:\\s\\a_x.rvt.partial"' in cmd[2]
    assert cmd[2].index("copy") < cmd[2].index("move")


def test_revit_backups(tmp_path):
    m = touch(str(tmp_path / "A.rvt"))
    touch(str(tmp_path / "A.0003.rvt"))
    touch(str(tmp_path / "AB.0001.rvt"))
    out = S.revit_backups(m)
    assert [os.path.basename(x["path"]) for x in out] == ["A.0003.rvt"]


def test_settings(tmp_path):
    d = str(tmp_path)
    s = S.load_settings(d)
    assert s["folder"] == os.path.join(d, "snapshots") and s["keep_per_model"] == 3 and s["max_total_gb"] == 5
    with open(os.path.join(d, "settings.json"), "w") as f:
        f.write('{"restore_points": {"enabled": false, "keep_per_model": 12}}')
    s = S.load_settings(d)
    assert s["enabled"] is False and s["keep_per_model"] == 12


def test_human_size():
    assert S.human_size(500) == "500 bytes"
    assert S.human_size(1536) == "1.5 KB"
    assert S.human_size(3 * 1024 ** 3) == "3.0 GB"


def test_plan_snapshot(tmp_path):
    settings = S.load_settings(str(tmp_path / "app"))
    model = touch(str(tmp_path / "proj" / "A.rvt"), 100)
    plan, why = S.plan_snapshot(settings, "A.rvt", model, model, "2026-12-07T10:00:00", "journal.0007", "save")
    assert why == "" and plan["dest"].endswith("A_20261207-100000_journal.0007_save.rvt")
    assert plan["folder"].startswith(settings["folder"])
    snap(plan["folder"], "A.rvt", "2026-12-07T10:00:00")
    assert S.plan_snapshot(settings, "A.rvt", model, model, "2026-12-07T10:05:00", "j", "sync")[1] == "too soon"
    assert S.plan_snapshot(settings, "A.rvt", model, model, "2026-12-07T11:00:00", "j", "sync",
                           free_bytes=10)[1] == "not enough disk space"
    assert S.plan_snapshot(dict(settings, enabled=False), "A.rvt", model, model, "2026-12-07T11:00:00",
                           "j", "save")[1] == "off"
    assert S.plan_snapshot(settings, "A.rvt", "x", "", "2026-12-07T11:00:00", "j", "save")[1] == "no local file"


def test_mark_crashes_picks_newest_before():
    snaps = [{"model": "A.rvt", "taken": "2026-12-07T09:00:00"},
             {"model": "A.rvt", "taken": "2026-12-07T10:00:00"},
             {"model": "A.rvt", "taken": "2026-12-07T12:00:00"},
             {"model": "B.rvt", "taken": "2026-12-07T10:30:00"}]
    session = {"exit": "crash", "end": "2026-12-07T11:00:00",
               "models": [{"name": "A.rvt"}]}
    S.mark_crashes(snaps, [{"session": session, "verdict": None},
                           {"session": {"exit": "clean"}, "verdict": None}])
    marked = [s["taken"][11:13] for s in snaps if s.get("before_crash")]
    assert marked == ["10"]


def test_budget_capped_by_free_disk():
    gb = 1024 ** 3
    s = S.load_settings("/nowhere")
    assert S.budget_bytes(s, None, 0) == 5 * gb
    assert S.budget_bytes(s, 100 * gb, 0) == 5 * gb          # 10% of 100 GB is more than 5
    assert S.budget_bytes(s, 18 * gb, 2 * gb) == 2 * gb      # 10% of 20 GB
    assert S.budget_bytes(dict(s, max_total_gb=50, max_disk_pct=50), 100 * gb, 0) == 50 * gb


def test_cleanup_age_keeps_newest(tmp_path):
    root = str(tmp_path)
    f = S.model_folder(root, "A.rvt", "a")
    snap(f, "A.rvt", "2026-11-20T10:00:00")
    snap(f, "A.rvt", "2026-11-25T10:00:00")
    plan = S.cleanup_plan(root, 3, 10 ** 9, now="2026-12-08T10:00:00", max_age_days=7)
    assert [os.path.basename(p)[2:10] for p in plan] == ["20261120"]
