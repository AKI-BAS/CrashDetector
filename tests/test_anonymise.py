# -*- coding: utf-8 -*-
import io
import os

import anonymise_journal as aj
from crashdetector import journal

SAMPLE = u"""' 0:< this journal = C:\\Users\\jdoe\\AppData\\Local\\Autodesk\\Revit\\Autodesk Revit 2026\\Journals\\journal.0001.txt
        "Username"  , "jdoeX1"
' 0:< Operation: User's Name jdoeX1_AB, User's Machine Name ACME-PC-07, Operation GUID 1
' 0:< ModelPath Created: Is server path = True, Region = "EMEA", Central server = "", Path = "CLD:\\\\EMEA\\{11111111-2222-3333-4444-555555555555}Secret%20Tower\\{66666666-7777-8888-9999-000000000000}2501-Secret-Tower.rvt"
' 0:< Third Party Updater 'X' registered for document '2501-Secret-Tower.rvt'.
  Jrn.Data  _
          "File Name"  , "IDOK" , "P:\\Clients\\Secret Tower\\2501-Secret-Tower-local.rvt"
' 0:< printer \\\\fs01.acme.local\\plotter on acme-pc-07.acme.local mail jdoe@acme.com
          , "PartialEdit"  ,  "2", "Value", "Secret Tower Hotel", "25", "25"
"""

SECRETS = ["jdoe", "ACME-PC-07", "Secret", "11111111-2222", "Clients", "fs01",
           "acme", "2501-"]


def test_sample_is_clean():
    out, a = aj.anonymise_text(SAMPLE, words=["ACME"])
    for s in SECRETS:
        assert s.lower() not in out.lower(), s
    assert "CLD:\\\\EMEA\\{" in out          # structure kept for the parser
    assert "Model_" in out and ".rvt" in out


def test_consistent_names():
    out, _ = aj.anonymise_text(SAMPLE)
    s = journal.parse_lines(out.splitlines(), "journal.0001")
    assert s["user"] == "user2"            # "jdoeX1" -> same token everywhere
    assert out.count("user2") >= 1
    name = [l for l in out.splitlines() if "registered for document" in l][0]
    assert name.split("'")[-2] in out.split("ModelPath Created")[1]


def test_file_round_trip_keeps_encoding(tmp_path):
    src = tmp_path / "in.txt"
    dst = tmp_path / "out.txt"
    with io.open(str(src), "wb") as f:
        f.write((SAMPLE + u"' 0:< 3.h\xe6\xf0\r\n").encode("utf-16"))
    a, leaks = aj.anonymise_file(str(src), str(dst), checks=["jdoe", "Secret"])
    assert leaks == []
    raw = open(str(dst), "rb").read()
    assert journal.detect_encoding(raw) == "utf-16"
    assert u"h\xe6\xf0" in raw.decode("utf-16")


def test_fixtures_have_no_real_user_folders():
    root = os.path.join(os.path.dirname(__file__), "fixtures", "journals")
    for case in os.listdir(root):
        for name in os.listdir(os.path.join(root, case)):
            lines, _ = journal.read_lines(os.path.join(root, case, name))
            for line in lines:
                if "C:\\Users\\" in line:
                    user = line.split("C:\\Users\\")[1].split("\\")[0]
                    assert user.startswith("user"), (case, user)
