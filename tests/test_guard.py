import os

from crashdetector import guard as G


def test_off_switch(tmp_path):
    d = str(tmp_path)
    assert not G.is_off(d)
    open(os.path.join(d, "settings.json"), "w").write('{"safe_mode": true}')
    assert G.is_off(d)
    open(os.path.join(d, "settings.json"), "w").write('not json')
    assert not G.is_off(d)
    open(os.path.join(d, "OFF"), "w").write("")
    assert G.is_off(d)


def test_breaker_errors_pause_for_the_day():
    data = {}
    for _ in range(2):
        assert G.record(data, "view-activated", "2026-12-08", False, 5) is None
    msg = G.record(data, "view-activated", "2026-12-08", False, 5)
    assert "paused Live Warnings (view check)" in msg and "Revit is not affected" in msg
    assert not G.allowed(data, "view-activated", "2026-12-08")
    assert G.record(data, "view-activated", "2026-12-08", False, 5) is None   # says it once
    assert G.allowed(data, "view-activated", "2026-12-09")
    assert G.allowed(data, "doc-opened", "2026-12-08")


def test_breaker_slow():
    data = {}
    for _ in range(2):
        G.record(data, "restore-points", "d", True, 900)
    assert G.allowed(data, "restore-points", "d")
    assert "was slow 3 times" in G.record(data, "restore-points", "d", True, 900)
    assert G.record({}, "x", "d", True, 100) is None


def test_load_save(tmp_path):
    d = str(tmp_path)
    assert G.load(d) == {}
    G.save(d, {"a": {"day": "d"}})
    assert G.load(d) == {"a": {"day": "d"}}
