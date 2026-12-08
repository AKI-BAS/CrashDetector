# -*- coding: utf-8 -*-
"""Reset Local Copy steps without any UI, so the window and the tests share them.

PURE module: runs in pyRevit's IronPython 2.7 and in CPython 3 (tests).
"""
from __future__ import print_function

import time

from crashdetector import cloudcache, view


class Choice(object):
    """One cached cloud model the user can reset."""

    def __init__(self, model, items, card):
        self.model, self.items, self.card = model, items, card

    @property
    def guid(self):
        return self.model.get("model_guid", "")


def choices(sessions, localappdata, version):
    """Models with a local copy, the ones Revit failed to load first."""
    rows, known = [], set()
    for m in cloudcache.known_cloud_models(sessions):
        known.add(m["model_guid"])
        items = cloudcache.find_cache_items(localappdata, version, m["model_guid"],
                                            m["project_guid"])
        if items:
            rows.append(Choice(m, items, view.cache_card(m, items, cloudcache.human_size)))
    for c in cloudcache.list_cached_models(localappdata, version):
        if c["model_guid"] in known:
            continue
        items = cloudcache.find_cache_items(localappdata, version, c["model_guid"],
                                            c["project_guid"])
        m = {"name": "Model %s" % c["model_guid"][:8], "model_guid": c["model_guid"],
             "project_guid": c["project_guid"], "project_name": "Name not in your journals",
             "last_seen": time.strftime("%Y-%m-%d", time.localtime(c["modified"]))}
        rows.append(Choice(m, items, view.cache_card(m, items, cloudcache.human_size)))
    rows.sort(key=lambda r: not r.card["damaged"])
    return rows


def plan(choice, localappdata, backup_root):
    """(backup folder, move plan, readable listing) for one model."""
    folder, moves = cloudcache.plan_reset(choice.items, localappdata, backup_root,
                                          choice.model["name"])
    return folder, moves, cloudcache.describe(choice.items, localappdata)


def backup_cards(backup_root):
    out = []
    for folder, manifest in cloudcache.list_backups(backup_root):
        model = manifest.get("model") or {}
        out.append({"folder": folder, "manifest": manifest,
                    "title": model.get("name", "?"),
                    "sub": "Reset on %s" % (manifest.get("at") or "?").replace("T", " ")[:16]})
    return out


class Flow(object):
    """What the Reset Local Copy window calls. open_guids() comes from Revit."""

    def __init__(self, sessions, localappdata, version, backup_root, open_guids, logger=None):
        self.sessions, self.localappdata, self.version = sessions, localappdata, version
        self.backup_root, self.open_guids, self.logger = backup_root, open_guids, logger

    def choices(self):
        return choices(self.sessions, self.localappdata, self.version)

    def plan(self, choice):
        return plan(choice, self.localappdata, self.backup_root)

    def is_open(self, choice):
        try:
            return choice.guid.lower() in set(g.lower() for g in self.open_guids())
        except Exception:   # noqa: BLE001 - if Revit can't tell us, let the move fail safely
            return False

    def run(self, choice, folder, moves):
        if self.is_open(choice):
            raise RuntimeError("%s is open in Revit" % choice.model["name"])
        try:
            cloudcache.execute(folder, moves, choice.model)
        except Exception:
            if self.logger:
                self.logger("Reset Local Copy: move failed, rolled back")
            raise
        if self.logger:
            self.logger("Reset Local Copy: moved %d items for %s to %s" % (
                len(moves), choice.model["name"], folder))

    def backups(self):
        return backup_cards(self.backup_root)

    def undo(self, card):
        cloudcache.undo(card["folder"], card["manifest"])
        if self.logger:
            self.logger("Reset Local Copy: undo for %s" % card["title"])
