# -*- coding: utf-8 -*-
import os

from crashdetector import classify, cloudcache, culprits, journal, preflight

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, "fixtures", "journals")


def rows(*cases):
    out = []
    for case, name in cases:
        s = journal.parse_journal(os.path.join(FIX, case, name))
        v = classify.classify(s) if (s["exit"] != "clean" or s.get("open_failures")) else None
        out.append({"session": s, "verdict": v})
    return out


VIEW = ("crash_view_link_2025", "journal.0264.txt")
LINK = ("open_failed_link_cache_2025", "journal.0277.txt")
RAM = ("crash_low_ram_network_2025_abbrev", "journal.0022.txt")
CLEAN = ("clean_saves_2025", "journal.0163.txt")


def test_culprits_from_a_view_crash():
    found = culprits.from_session(rows(VIEW)[0]["session"])
    keys = [(c["kind"], c["id"], c["cls"]) for c in found]
    assert ("element", 7697868, "RvtLinkInstance") in keys
    assert ("view", 8129245, "DBViewPlan") in keys
    assert ("element", 8231190, "LinearDimString") in keys
    assert all(c["model"] == "Model_04.rvt" for c in found)


def test_tally_counts_repeats_and_link_caches():
    r = rows(VIEW, VIEW, LINK)
    r[1]["session"] = dict(r[1]["session"], id="journal.0265")
    t = culprits.tally(r)
    top = t[0]
    assert top["count"] == 2 and top["failures"] == 2
    assert top["sessions"] == ["journal.0264", "journal.0265"]
    link = [e for e in t if e["kind"] == "link_cache"][0]
    assert link["name"] == "Model_09.rvt" and link["model"] == "Model_08.rvt"
    assert culprits.describe(link) == "The local copy of the link Model_09.rvt failed to load (1 time)."
    assert culprits.describe(top).startswith("Linked model 7697868 was being handled")


def facts(**kw):
    f = {"model": "Model_04.rvt", "ram": {"free_mb": 30000, "total_mb": 65536},
         "warnings": 120, "links": [], "addins": [], "lookup": lambda i: (True, "")}
    f.update(kw)
    return f


def by_id(result):
    return dict((c["id"], c) for c in result["checks"])


def test_repeat_culprit_in_the_open_model_is_a_risk():
    r = rows(VIEW, VIEW)
    r[1]["session"] = dict(r[1]["session"], id="journal.0265")
    res = preflight.run(facts(lookup=lambda i: (True, "Plan Level 1") if i == 8129245 else (True, "")),
                        r, [])
    c = by_id(res)["culprits"]
    assert c["status"] == "risk"
    assert "plan view 8129245 (Plan Level 1)" in c["detail"]
    assert {"id": "show_in_view", "label": "Open plan view 8129245 and select the item",
            "view_id": 8129245, "element_ids": [7697868]} in c["actions"]
    # the floor plan names the annotation Revit was drawing, and the button selects it there
    assert {"id": "show_in_view", "label": "Open plan view 8129289 and select the item",
            "view_id": 8129289, "element_ids": [8231190]} in c["actions"]
    assert "While drawing it, Revit was handling dimension 8231190" in c["detail"]
    assert not any(a["id"] == "select" for a in c["actions"])   # no second button for the same item
    assert c["evidence"][0][0] == "journal.0264 line 13322"
    assert res["checks"][0]["status"] == "risk"
    assert res["headline"].startswith("Model_04.rvt: 1 thing to fix first")


def test_deleted_culprits_and_other_models_are_fine():
    r = rows(VIEW)
    c = by_id(preflight.run(facts(lookup=lambda i: (False, "")), r, []))["culprits"]
    assert c["status"] == "ok" and "no longer in the model" in c["detail"]
    c = by_id(preflight.run(facts(model="Other.rvt"), r, []))["culprits"]
    assert c["status"] == "ok"


def test_damaged_link_copy_is_flagged_with_reset():
    r = rows(LINK)
    models = cloudcache.known_cloud_models([x["session"] for x in r])
    f = facts(model="Model_08.rvt", links=[{"name": "Model_09.rvt", "guid": ""}])
    c = by_id(preflight.run(f, r, models))["links"]
    assert c["status"] == "risk"
    assert c["actions"][0]["id"] == "reset" and c["actions"][0]["label"].endswith("Model_09.rvt")


def test_memory_thresholds_and_history():
    r = rows(RAM)
    c = by_id(preflight.run(facts(ram={"free_mb": 1500, "total_mb": 16384}), r, []))["memory"]
    assert c["status"] == "risk" and "crashed from low memory 1 time" in c["detail"]
    c = by_id(preflight.run(facts(ram={"free_mb": 3000, "total_mb": 16384}), [], []))["memory"]
    assert c["status"] == "warn"
    res = preflight.run(facts(), rows(CLEAN), [])
    assert res["status"] == "ok" and res["headline"] == "Model_04.rvt looks ready."


def test_warnings_and_addins():
    assert by_id(preflight.run(facts(warnings=2500), [], []))["warnings"]["status"] == "risk"
    assert by_id(preflight.run(facts(warnings=800), [], []))["warnings"]["status"] == "warn"
    r = rows(("crash_startup_pyrevit_2026", "journal.0009.txt"))
    c = by_id(preflight.run(facts(addins=["PyRevitLoader"]), r, []))["addins"]
    assert c["status"] == "warn" and "PyRevitLoader" in c["detail"]


def test_no_em_dashes():
    for name in ("culprits.py", "preflight.py"):
        with open(os.path.join(HERE, "..", "lib", "crashdetector", name), encoding="utf-8") as f:
            assert u"—" not in f.read()
