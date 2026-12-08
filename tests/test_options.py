import json
import os

from crashdetector import guard, options as O, snapshots, watch


def test_defaults_are_the_lean_ones(tmp_path):
    v = O.load(str(tmp_path))
    assert v[("restore_points", "keep_per_model")] == 3
    assert v[("restore_points", "max_total_gb")] == 5
    assert v[("restore_points", "max_disk_pct")] == 10
    assert v[("restore_points", "max_age_days")] == 7
    assert v[("", "safe_mode")] is False


def test_parse_limits():
    vals, errs = O.parse({("restore_points", "keep_per_model"): "12",
                          ("restore_points", "max_total_gb"): "7,5",
                          ("restore_points", "max_disk_pct"): "90",
                          ("restore_points", "max_age_days"): "abc",
                          ("live_warnings", "enabled"): False})
    assert vals[("restore_points", "keep_per_model")] == 12
    assert vals[("restore_points", "max_total_gb")] == 7.5
    assert errs[("restore_points", "max_disk_pct")] == "Between 1 and 50."
    assert errs[("restore_points", "max_age_days")] == "Type a number."
    assert vals[("live_warnings", "enabled")] is False


def test_save_is_read_by_every_part(tmp_path):
    d = str(tmp_path)
    with open(os.path.join(d, "settings.json"), "w") as f:
        f.write('{"other": 1, "restore_points": {"folder": "X"}}')
    O.save(d, {("restore_points", "keep_per_model"): 20, ("live_warnings", "ram_low_mb"): 4096,
               ("", "safe_mode"): True})
    data = json.load(open(os.path.join(d, "settings.json")))
    assert data["other"] == 1 and data["restore_points"]["folder"] == "X"
    assert snapshots.load_settings(d)["keep_per_model"] == 20
    assert watch.load_settings(d)["ram_low_mb"] == 4096
    assert guard.is_off(d)
    assert O.load(d)[("restore_points", "keep_per_model")] == 20
