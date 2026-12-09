# -*- coding: utf-8 -*-
"""Verdicts on the real (anonymised) journals in tests/fixtures/journals."""
import copy
import os

import pytest

from crashdetector import classify, journal

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, "fixtures", "journals")


def fx(case, name):
    return os.path.join(FIX, case, name)


CASES = {
    "view_link": fx("crash_view_link_2025", "journal.0264.txt"),
    "worksets": fx("crash_enable_worksharing_2026", "journal.0007.txt"),
    "startup": fx("crash_startup_pyrevit_2026", "journal.0009.txt"),
    "no_start": fx("crash_startup_no_addins_2025", "journal.0318.txt"),
    "ram1": fx("crash_low_ram_network_2025_abbrev", "journal.0022.txt"),
    "ram2": fx("crash_low_ram_network2_2025_abbrev", "journal.0067.txt"),
    "clean1": fx("clean_no_model_2025", "journal.0160.txt"),
    "clean2": fx("clean_saves_2025", "journal.0163.txt"),
    "clean3": fx("clean_new_project_2025", "journal.0165.txt"),
}


@pytest.fixture(scope="module")
def sessions():
    return dict((k, journal.parse_journal(p, dump_files=[])) for k, p in CASES.items())


def verdict(sessions, key, **kw):
    return classify.classify(sessions[key], **kw)


def lines_of(v):
    return [e["line"] for e in v["evidence"]]


def test_rules_file_loads():
    rules = classify.load_rules()
    assert rules["rules"] and rules["checks"]
    for r in rules["rules"]:
        assert r["category"] in classify.PRIORITY + ["random", "unknown"]
        assert r["cause"] and r["fix"]


@pytest.mark.parametrize("key", ["clean1", "clean2", "clean3"])
def test_clean_sessions_get_no_verdict(sessions, key):
    assert verdict(sessions, key) is None


@pytest.mark.parametrize("key", ["view_link", "worksets", "startup", "ram1", "ram2"])
def test_every_verdict_has_evidence(sessions, key):
    v = verdict(sessions, key)
    assert v["evidence"]
    assert v["cause"] and v["fix"]
    assert v["confidence"] in ("high", "medium", "low")
    lines, _ = journal.read_lines(CASES[key])
    for e in v["evidence"]:
        if e["line"] and not e["text"].startswith(("RAM:", "Add-in ", "Journal ends")):
            src = " ".join(lines[e["line"] - 1].strip().lstrip("'").split())
            assert e["text"][:25] in src or src[:25] in e["text"], e


def test_view_link_is_graphics(sessions):
    v = verdict(sessions, "view_link")
    assert (v["category"], v["confidence"]) == ("graphics", "medium")
    assert "RvtLinkInstance" in v["cause"]
    assert 13322 in lines_of(v) and 13325 in lines_of(v)


def test_worksets_is_sync_low(sessions):
    v = verdict(sessions, "worksets")
    assert (v["category"], v["confidence"]) == ("sync", "low")
    assert 2789 in lines_of(v) and 2798 in lines_of(v)
    assert "worksets" in v["cause"]


def test_startup_is_addin_low(sessions):
    v = verdict(sessions, "startup")
    assert (v["category"], v["confidence"], v["addin"]) == ("addin", "low", "PyRevitLoader")


@pytest.mark.parametrize("key", ["ram1", "ram2"])
def test_low_ram_is_memory_high(sessions, key):
    v = verdict(sessions, key)
    assert (v["category"], v["confidence"]) == ("memory", "high")
    assert "14188 MB" in v["cause"]
    others = [s["category"] for s in v["signals"] if s["category"] != "memory"]
    assert "sync" in others      # the network drops show up as a weaker signal


# ------------------------------------------------------- Event Log input

def test_eventlog_graphics_driver(sessions):
    ev = [{"event_id": 1000, "time": "2026-12-07T13:14:54", "module": "nvwgf2umx.dll",
           "module_version": "31.0.15.3699", "exception": "0xc0000005",
           "text": "Faulting application name: Revit.exe, version: 25.5.0.57\r\n"
                   "Faulting module name: nvwgf2umx.dll, version: 31.0.15.3699"}]
    v = verdict(sessions, "view_link", eventlog=ev)
    assert (v["category"], v["confidence"]) == ("graphics", "high")
    assert any("nvwgf2umx.dll" in e["text"] for e in v["evidence"])


def test_eventlog_addin_module(sessions):
    ev = [{"event_id": 1000, "time": "2026-12-07T11:38:58", "module": "DiRoots.One.Loader.dll",
           "module_version": "2.9.0.0", "exception": "0xc0000005",
           "text": "Faulting module name: DiRoots.One.Loader.dll, version: 2.9.0.0"}]
    v = verdict(sessions, "worksets", eventlog=ev)
    assert (v["category"], v["addin"], v["confidence"]) == ("addin", "DiRoots.One", "high")


def test_journal_ending_during_startup_is_a_startup_failure(sessions):
    # every add-in started, nothing mid-start: Revit never finished starting
    s = copy.deepcopy(sessions["startup"])
    for a in s["addins"]:
        a["started"] = True
    assert s["started"] is False
    v = classify.classify(s)
    assert (v["category"], v["confidence"]) == ("startup", "medium")
    assert any(e["text"].startswith("Journal ends") for e in v["evidence"])


def test_unknown_exit_without_signals_stays_unknown(sessions):
    s = copy.deepcopy(sessions["startup"])
    for a in s["addins"]:
        a["started"] = True
    s["started"] = True
    v = classify.classify(s)
    assert (v["category"], v["confidence"]) == ("unknown", "low")
    assert v["evidence"][0]["text"].startswith("Journal ends")


def test_crash_without_signals_is_random(sessions):
    s = copy.deepcopy(sessions["view_link"])
    s["events"] = [e for e in s["events"] if "System exception" not in e["text"]]
    v = classify.classify(s)
    assert v["category"] == "random"
    assert v["evidence"][0]["line"] == 13325


# ------------------------------------------------------- history

def _crash_copy(s, sid, end):
    c = copy.deepcopy(s)
    c["id"], c["end"] = sid, end
    return c


def test_repeat_model_adds_model_health(sessions):
    base = sessions["worksets"]
    history = [_crash_copy(base, "journal.0001", "2026-12-01T10:00:00"),
               _crash_copy(base, "journal.0002", "2026-12-03T10:00:00")]
    v = classify.classify(base, history=history + [base])
    cats = [s["category"] for s in v["signals"]]
    assert "model_health" in cats
    assert v["category"] == "model_health"     # 3 > the weak worksets signal (2)


def test_old_crashes_do_not_count(sessions):
    base = sessions["worksets"]
    history = [_crash_copy(base, "journal.0001", "2026-01-01T10:00:00"),
               _crash_copy(base, "journal.0002", "2026-02-01T10:00:00")]
    v = classify.classify(base, history=history)
    assert "model_health" not in [s["category"] for s in v["signals"]]


def test_unfinished_sync_is_sync(sessions):
    s = copy.deepcopy(sessions["view_link"])
    # drop the "done" marker of the second sync: the crash now hits mid-sync
    s["events"] = [e for e in s["events"] if e["line"] != 13204]
    sigs = classify.signals(s)
    assert any(x["rule"] == "operation_unfinished" and "sync" in x["cause"] for x in sigs)


def test_rules_can_be_edited(tmp_path, sessions):
    import json
    rules = json.load(open(classify.RULES_PATH))
    for r in rules["rules"]:
        if r["id"] == "graphics_view_regen":
            r["category"], r["weight"] = "model_health", 6
    p = tmp_path / "rules.json"
    p.write_text(json.dumps(rules))
    v = classify.classify(sessions["view_link"], rules=classify.load_rules(str(p)))
    assert (v["category"], v["confidence"]) == ("model_health", "high")


def test_revit_failing_before_any_addin_is_a_startup_failure(sessions):
    # journal.0318: Revit 2025.5, 0xc0000005 about a second after the link servers registered
    s = sessions["no_start"]
    assert s["started"] is False and s["addins"] == []
    later = {"exit": "clean", "revit_version": "2026", "start": "2026-12-09T11:20:00"}
    v = classify.classify(s, history=[s, later])
    assert (v["category"], v["confidence"]) == ("startup", "high")
    assert "before any add-in had loaded" in v["cause"]
    assert "Revit 2026 started fine" in v["cause"]
    assert "Startup Doctor" in v["fix"]
    assert any("0xc0000005" in e["text"] for e in v["evidence"])
    assert any("RegisterExternalServer" in e["text"] for e in v["evidence"])
    from crashdetector import view
    assert view.actions(s, v)[0]["id"] == "startup_doctor"
    assert view.CATEGORY_LINE["startup"] == "Revit failed to start."
