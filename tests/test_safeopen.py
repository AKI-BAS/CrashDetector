from crashdetector import safeopen

CLD = "CLD:\\\\EMEA\\{11111111-1111-1111-1111-111111111111}Proj\\{22222222-2222-2222-2222-222222222222}Tower.rvt"


def session(models, exit="crash", end="2026-12-08T10:00:00", failures=None, cloud=None):
    return {"id": "journal.1", "exit": exit, "end": end, "start": end, "models": models,
            "open_failures": failures or [], "cloud_models": cloud or {}}


def row(s, category="addin"):
    v = {"category": category} if s["exit"] != "clean" or s["open_failures"] else None
    return {"session": s, "verdict": v}


def test_candidates_from_rows():
    rows = [
        row(session([{"name": "House.rvt", "path": "C:\\p\\House.rvt", "workshared": False}], end="2026-12-08T12:00:00")),
        row(session([{"name": "Tower.rvt", "path": CLD, "workshared": True}]), category="corruption"),
        row(session([{"name": "House.rvt", "path": "C:\\p\\House.rvt"}], exit="clean", end="2026-12-07T09:00:00")),
        row(session([{"name": "Link.rvt", "path": "C:\\p\\Link.rvt", "link": True}])),
    ]
    c = safeopen.candidates(rows, exists=lambda p: True)
    assert [x["name"] for x in c] == ["House.rvt", "Tower.rvt"]
    house, tower = c
    assert house["kind"] == "file" and house["problems"] == 1 and house["last_problem"] == "addin"
    assert tower["kind"] == "cloud" and tower["region"] == "EMEA"
    assert tower["model_guid"] == "22222222-2222-2222-2222-222222222222"
    assert safeopen.default_options(tower) == {"close_worksets": True, "unload_links": False, "audit": True}
    assert safeopen.default_options(house)["unload_links"] is True
    assert safeopen.default_options(house)["audit"] is False


def test_failed_cloud_open_is_offered():
    g = "33333333-3333-3333-3333-333333333333"
    s = session([], exit="clean", failures=[{"requested": "Big.rvt", "requested_guid": g}],
                cloud={g: {"name": "Big.rvt", "project_guid": "44444444-4444-4444-4444-444444444444", "path": ""}})
    c = safeopen.candidates([row(s)])
    assert len(c) == 1 and c[0]["open_failed"] and c[0]["kind"] == "cloud"
    assert c[0]["project_guid"].startswith("4444")
    assert safeopen.default_options(c[0])["audit"] is True
    assert safeopen.card(c[0])["badge"] == "WOULD NOT OPEN"


def test_blockers():
    rows = [row(session([{"name": "Gone.rvt", "path": "C:\\p\\Gone.rvt"}]))]
    gone = safeopen.candidates(rows, exists=lambda p: False)[0]
    assert "not there" in safeopen.blocker(gone)
    open_now = safeopen.candidates(rows, open_paths=["c:\\p\\gone.rvt"], exists=lambda p: True)[0]
    assert open_now["is_open"] and "Close it first" in safeopen.blocker(open_now)
    srv = safeopen.candidates([row(session([{"name": "S.rvt", "path": "RSN://srv/S.rvt"}]))])[0]
    assert srv["kind"] == "server" and safeopen.blocker(srv)
    ok = safeopen.candidates(rows, exists=lambda p: True)[0]
    assert safeopen.blocker(ok) == ""


def test_copy_path_never_reuses_a_name():
    taken = {"C:\\d\\House_SAFE_20261209-1015.rvt"}
    p = safeopen.copy_path("C:\\d", "House.rvt", "2026-12-09T10:15:33", exists=lambda x: x.replace("/", "\\") in taken)
    assert p.endswith("House_SAFE_20261209-1015-2.rvt")
    assert safeopen.safe_name('a:b?.rvt') == "a_b_"


def test_cleanup_only_our_copies_newest_kept():
    files = [("d/A_SAFE_20261201-1000.rvt", 1), ("d/A_SAFE_20261202-1000.rvt", 2),
             ("d/B_SAFE_20261203-1000-2.rvt", 3), ("d/B_SAFE_20261204-1000.rvt", 4),
             ("d/MyModel.rvt", 0), ("d/notes.txt", 0)]
    assert safeopen.cleanup_plan(files, keep=3) == ["d/A_SAFE_20261201-1000.rvt"]


def test_steps_say_what_happens():
    file_c = safeopen.browse_candidate("C:\\p\\House.rvt")
    file_c["workshared"] = True
    text = " ".join(safeopen.steps(file_c, {"close_worksets": True, "unload_links": True, "audit": True}))
    assert "Copies House.rvt" in text and "links off" in text and "detached" in text
    assert "worksets start closed" in text and "Audits" in text
    for line in safeopen.steps(file_c, safeopen.default_options(file_c)) + [safeopen.why(file_c)]:
        assert u"\u2014" not in line
