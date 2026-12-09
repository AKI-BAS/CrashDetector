import io
import os
import re

from crashdetector import doctor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def ps1():
    with io.open(os.path.join(ROOT, "tools", "StartupDoctor.ps1"), encoding="ascii") as f:
        return f.read()


def test_command_opens_the_window_without_a_console():
    cmd = doctor.command("2025", root="C:\\cd")
    assert cmd[0] == "wscript.exe" and cmd[1].endswith("StartupDoctor.vbs") and cmd[-1] == "2025"
    assert doctor.command("2025; del x", root="C:\\cd")[-1].endswith("StartupDoctor.vbs")


def test_the_tool_ships_with_the_extension():
    for name in ("StartupDoctor.vbs", "StartupDoctor.ps1", "StartupDoctor.bat", "StartupDoctor.ico"):
        assert os.path.exists(os.path.join(ROOT, "tools", name)), name


def test_the_vbs_hides_the_console_and_runs_wpf_on_an_sta_thread():
    with io.open(os.path.join(ROOT, "tools", "StartupDoctor.vbs"), encoding="ascii") as f:
        vbs = f.read()
    assert "-WindowStyle Hidden" in vbs and "-STA" in vbs and ", 0, False" in vbs


def test_the_window_needs_no_typing():
    code = ps1()
    assert "Read-Host" not in code and "Write-Host" not in code
    assert "XamlReader" in code and "ShowDialog" in code


def test_every_click_and_tick_is_wrapped():
    code = ps1()
    for m in re.finditer(r"\.Add_(Click|Tick)\(\{(.*)", code):
        rest = m.group(2).strip()
        assert rest.startswith("Safe {") or rest.startswith("param($s, $e) Safe {") or "$Win.Close()" in rest, m.group(0)


def test_balanced_braces_and_parens():
    code = re.sub(r'"[^"\r\n]*"', '""', ps1())
    code = re.sub(r"'[^'\r\n]*'", "''", code)
    code = re.sub(r"(?m)#.*$", "", code)
    for a, b in ("{}", "()", "[]"):
        assert code.count(a) == code.count(b), (a, code.count(a), code.count(b))


def test_xaml_parses():
    import xml.dom.minidom
    xaml = ps1().split('$Xaml = @"')[1].split('"@')[0]
    xml.dom.minidom.parseString(xaml.strip())
