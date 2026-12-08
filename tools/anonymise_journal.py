# -*- coding: utf-8 -*-
"""Strip usernames, machine and server names, paths, model and project
names from a Revit journal so it can be committed as a test fixture.

    python tools/anonymise_journal.py IN OUT [--term OLD=NEW ...] [--word WORD ...]

Replacements are consistent inside one file (the same model name always
becomes the same Model_NN.rvt), so the parser still sees a coherent session.
The output keeps the input's encoding and line ends.

--term OLD=NEW  extra literal replacement (e.g. a printer or office name)
--word WORD     replace WORD only as a whole word (e.g. a firm's initials)
--check WORD    after anonymising, fail if WORD is still in the output

Runs in CPython 3 and IronPython 2.7. Always read the output before
committing it: the rules catch the usual leaks, not every possible one.
"""
from __future__ import print_function

import io
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lib"))
from crashdetector.journal import detect_encoding  # noqa: E402

GUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"

# Paths under these stay as they are (Revit, Windows, Autodesk build paths).
KEEP_PATH = re.compile(
    r"^(C:\\+(Program Files|ProgramData|Windows|projects\\+cefsharp)|[A-Z]:\\Ship)", re.I)


class Anonymiser(object):

    def __init__(self, terms=None, words=None):
        self.terms = list(terms or [])     # [(old, new)]
        self.words = list(words or [])
        self.maps = {}                     # kind -> {original: replacement}

    def token(self, kind, original, fmt):
        m = self.maps.setdefault(kind, {})
        if original not in m:
            m[original] = fmt % (len(m) + 1)
        return m[original]

    # -- discovery: find the sensitive strings first, replace them after
    def discover(self, text):
        for rx in (r"C:\\Users\\([^\\\"'\r\n]+)\\",
                   r'"Username"\s*,\s*"([^"]+)"',
                   r"User's Name ([^,\s]+)"):
            for m in re.finditer(rx, text):
                self.token("user", m.group(1), "user%d")
        for rx in (r"Machine Name ([^,\s]+)",
                   r"found for host ([^:\s]+):",
                   # UNC \\server\share, not "CLD:\\EMEA\" or escaped JSON paths
                   r"(?:^|(?<=[\s\"'=,(]))\\\\([A-Za-z0-9_-]+)(?:\.[A-Za-z0-9.-]+)?\\",
                   r"\b([A-Za-z0-9_-]+)\.[A-Za-z0-9-]+\.local\b"):
            for m in re.finditer(rx, text):
                self.token("host", m.group(1), "HOST%d")
        for m in re.finditer(r"\b[A-Za-z0-9_-]+\.([A-Za-z0-9-]+)\.local\b", text):
            self.token("domain", m.group(1), "domain%d")
        # Autodesk user id folder in the collaboration cache
        for m in re.finditer(r"CollaborationCache\\([A-Z0-9]{8,})\\", text):
            self.token("adskid", m.group(1), "ADSKUSER%d")
        for m in re.finditer(r"x-ads-ctx-user=([A-Za-z0-9]{8,})", text):
            self.token("adskid", m.group(1), "ADSKUSER%d")
        # cloud project / model GUIDs and ids
        for m in re.finditer(r"CLD:\\\\\w+\\\{(" + GUID + r")\}([^\\{}\"]*)\\\{(" + GUID + r")\}", text):
            self.token("guid", m.group(1).lower(), "aaaaaaaa-0000-0000-0000-%012d")
            self.token("guid", m.group(3).lower(), "aaaaaaaa-0000-0000-0000-%012d")
            if m.group(2):
                folder = m.group(2)
                plain = folder.replace("%20", " ")
                rep = self.token("project", plain, "CloudProject%d")
                self.maps["project"][folder] = rep
        for m in re.finditer(r"\bb\.(" + GUID + r")", text):
            self.token("guid", m.group(1).lower(), "aaaaaaaa-0000-0000-0000-%012d")
        for m in re.finditer(r"dm\.lineage:([A-Za-z0-9_-]{10,})", text):
            self.token("lineage", m.group(1), "LINEAGE%d")
        # model, family and template file names
        for m in re.finditer(r"(?:^|[\\/}'\"\[=:]|, )([^\\/'\"\[\]{}:=,\r\n]+?)\.(rvt|rfa|rte|rft)\b",
                             text, re.M | re.I):
            stem = m.group(1).strip()
            if len(stem) < 6 or re.match(r"^\{?" + GUID + r"\}?$", stem) or re.match(GUID, stem):
                continue
            self.token("model", stem, "Model_%02d")

    # -- replacement
    def apply(self, text):
        text = self._paths(text)
        # relative paths like ..\..\Users\me\Desktop\Project X\file.rte
        text = re.sub(r"(\\Users\\[^\\\"'\r\n]+\\)(?!AppData\\|Folder\d)([^\"'\r\n<>|=;,]*\\)",
                      lambda m: m.group(1) + self.token("folder", m.group(2)[:-1], "Folder%d") + "\\",
                      text)
        pairs = []
        for kind in ("project", "model", "user", "host", "domain", "adskid", "lineage"):
            for old, new in self.maps.get(kind, {}).items():
                pairs.append((old, new))
        pairs.extend(self.terms)
        # longest first so "user1ABC" goes before "user1"
        pairs.sort(key=lambda p: -len(p[0]))
        for old, new in pairs:
            if old:
                text = text.replace(old, new)
        for old, new in self.maps.get("guid", {}).items():
            text = re.sub(re.escape(old), new, text, flags=re.I)
        # text the user typed into dialogs and grids (project names, notes)
        text = re.sub(r'("PartialEdit"\s*,\s*"\d+"\s*,\s*"[^"]*"\s*,\s*")([^"]*)(")',
                      self._typed, text)
        text = re.sub(r'("ReplaceContents"\s*,\s*")([^"]*)(")', self._typed, text)
        for w in self.words:
            text = re.sub(r"\b%s\b" % re.escape(w), "FIRM", text)
        text = re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "user@example.com", text)
        text = re.sub(r"\b(?:\d{1,3}\.){3}\d{1,3}\b(?!\.)", self._ip, text)
        text = re.sub(r"\bfe80::[0-9a-fA-F:]+(%\d+)?", "fe80::1", text)
        return text

    def _typed(self, m):
        if not m.group(2).strip():
            return m.group(0)
        return m.group(1) + self.token("typed", m.group(2), "TEXT%d") + m.group(3)

    def _ip(self, m):
        ip = m.group(0)
        parts = ip.split(".")
        # version numbers look like IPs (25.5.0.57); only touch private ranges
        if parts[0] in ("10", "192", "172") or ip.startswith("127."):
            return "10.0.0.1"
        return ip

    def _paths(self, text):
        # Drive paths outside Windows/Revit folders: replace the folders.
        # (?<![A-Za-z]) keeps "CLD:\\" from looking like drive D:.
        def repl(m):
            path = m.group(0)
            if KEEP_PATH.match(path):
                return path
            parts = re.split(r"\\", path)
            if re.match(r"C:\\Users\\", path, re.I):
                # user name is replaced later; AppData is Revit's own,
                # anything else (Desktop, Documents) can name projects
                if len(parts) <= 4 or parts[3].lower() == "appdata":
                    return path
                inner = "\\".join(parts[3:-1])
                if not inner:
                    return path
                rep = self.token("folder", inner, "Folder%d")
                return "\\".join(parts[:3] + [rep, parts[-1]])
            last = parts[-1]
            folder = "\\".join(parts[:-1])
            if not folder or folder.endswith(":"):
                return path
            rep = self.token("folder", folder, "%s:\\Projects\\Folder%%d" % path[0])
            return rep + "\\" + last
        return re.sub(r"(?<![A-Za-z])[A-Za-z]:\\[^\"'\r\n<>|=;,]*", repl, text)


def anonymise_text(text, terms=None, words=None):
    a = Anonymiser(terms, words)
    a.discover(text)
    return a.apply(text), a


def anonymise_file(src, dst, terms=None, words=None, checks=None):
    with io.open(src, "rb") as f:
        raw = f.read()
    enc = detect_encoding(raw)
    text = raw.decode(enc, "replace")
    out, a = anonymise_text(text, terms, words)
    leaks = [w for w in (checks or []) if w.lower() in out.lower()]
    with io.open(dst, "wb") as f:
        f.write(out.encode(enc, "replace"))
    return a, leaks


def main(argv):
    args = list(argv)
    terms, words, checks, files = [], [], [], []
    while args:
        a = args.pop(0)
        if a == "--term":
            old, _, new = args.pop(0).partition("=")
            terms.append((old, new or "X"))
        elif a == "--word":
            words.append(args.pop(0))
        elif a == "--check":
            checks.append(args.pop(0))
        else:
            files.append(a)
    if len(files) != 2:
        print(__doc__)
        return 2
    a, leaks = anonymise_file(files[0], files[1], terms, words, checks)
    for kind in sorted(a.maps):
        print("%-8s %d replaced" % (kind, len(a.maps[kind])))
    if leaks:
        print("STILL IN OUTPUT: " + ", ".join(leaks))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
