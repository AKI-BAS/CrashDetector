import glob
import os

from crashdetector import dashboard, report

HERE = os.path.dirname(os.path.abspath(__file__))


def rows():
    paths = sorted(p for p in glob.glob(os.path.join(HERE, "fixtures", "journals", "*", "*.txt"))
                   if "no_addins" not in p)     # newer than the "now" these counts use
    return report.build_rows(report.load_sessions(paths))


SNAPS = [{"model": "Model_04.rvt", "taken": "2026-12-07T11:05:12", "size": 100},
         {"model": "Model_04.rvt", "taken": "2026-12-07T13:01:40", "size": 50}]


def test_summarize_counts():
    d = dashboard.summarize(rows(), SNAPS, "2026-12-08T10:30:00")
    assert d["sessions"] == 9
    assert d["failures"] == 6 and d["open_failed"] == 1 and d["crashes"] == 5
    assert d["clean_pct"] == 33
    assert d["restore_points"] == 2 and d["restore_bytes"] == 150
    assert len(d["by_day"]) == 30 and d["by_day"][-1]["day"] == "2026-12-08"
    dec7 = [x for x in d["by_day"] if x["day"] == "2026-12-07"][0]
    assert dec7 == {"day": "2026-12-07", "sessions": 4, "failures": 4}
    assert d["causes"][0] == ("memory", 2)
    assert ("damaged_link", 1) in d["causes"]
    m4 = [m for m in d["models"] if m["name"] == "Model_04.rvt"][0]
    assert m4["failures"] == 2 and m4["restore_points"] == 2 and m4["last_restore"] == "2026-12-07T13:01:40"
    assert d["models"][0]["name"] == "Model_04.rvt"
    assert d["recent"][0]["journal"] == "journal.0277" and d["recent"][0]["line"] == 6413


def test_render_is_offline_and_escaped():
    d = dashboard.summarize(rows(), SNAPS, "2026-12-08T10:30:00")
    d["models"][0]["name"] = "<script>x</script>.rvt"
    html = dashboard.render(d, {"fonts": {"CD Inter": "AAAA"}})
    assert html.startswith("<!DOCTYPE html>")
    assert "<script>x</script>" not in html and "&lt;script&gt;" in html
    assert "http://" not in html.replace("http://www.w3.org", "") and "https://" not in html
    assert "font-family:'CD Inter';src:url(data:font/ttf;base64,AAAA)" in html
    assert "Sessions per day" in html and "Show as a table" in html


def test_render_empty():
    d = dashboard.summarize([], [], "2026-12-08T10:30:00")
    html = dashboard.render(d)
    assert "No crashes or failed opens" in html and d["clean_pct"] is None


def test_load_assets():
    a = dashboard.load_assets(os.path.join(HERE, "..", "lib", "crashdetector", "ui"))
    assert sorted(a["fonts"]) == sorted(dashboard.FONT_FILES) and a["logo"] and a["art"]
    assert dashboard.load_assets("/nowhere")["fonts"] == {}
