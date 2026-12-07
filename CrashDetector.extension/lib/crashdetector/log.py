# -*- coding: utf-8 -*-
"""Small rotating log in %LOCALAPPDATA%\\CrashDetector\\log.txt. Never raises."""
from __future__ import print_function

import io
import os
import time

MAX_BYTES = 256 * 1024


def app_dir():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "CrashDetector")


def log(message, path=None):
    try:
        path = path or os.path.join(app_dir(), "log.txt")
        folder = os.path.dirname(path)
        if not os.path.isdir(folder):
            os.makedirs(folder)
        if os.path.exists(path) and os.path.getsize(path) > MAX_BYTES:
            old = path + ".1"
            if os.path.exists(old):
                os.remove(old)
            os.rename(path, old)
        line = u"%s  %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), message)
        with io.open(path, "a", encoding="utf-8") as f:
            f.write(line)
    except Exception:   # noqa: BLE001 - logging must never break anything
        pass
