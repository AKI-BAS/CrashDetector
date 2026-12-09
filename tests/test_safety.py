"""Guarantees that CrashDetector can't break Revit, checked on the source.

- Hooks: everything at module level is inside one try with a bare except.
- Nothing changes a model: no transactions, no save, sync, delete or purge calls.
- No network.
- Only IronPython 2.7 syntax (no f-strings, nonlocal, keyword-only args ...).
- Files are only removed in the few places that are allowed to.
"""
import ast
import io
import os
import re

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def sources():
    for base in ("lib", "hooks", "CrashDetector.tab"):
        for d, _, files in os.walk(os.path.join(ROOT, base)):
            for f in files:
                if f.endswith(".py"):
                    p = os.path.join(d, f)
                    with io.open(p, encoding="utf-8") as fh:
                        yield os.path.relpath(p, ROOT).replace("\\", "/"), fh.read()


def test_hooks_cannot_raise():
    hooks = [(p, s) for p, s in sources() if p.startswith("hooks/")]
    assert len(hooks) >= 4
    for p, s in hooks:
        body = ast.parse(s).body
        if isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
            body = body[1:]
        assert len(body) == 1 and isinstance(body[0], ast.Try), p
        assert any(h.type is None for h in body[0].handlers), p + " needs a bare except"


MODEL_CHANGES = re.compile(r"\bTransaction(Group)?\s*\(|SubTransaction\s*\(|\.SynchronizeWithCentral\s*\(|"
                           r"\bdoc\.Save(As)?\s*\(|\.Delete\s*\(|\bPurge|\.Regenerate\s*\(")


def test_nothing_changes_a_model():
    for p, s in sources():
        assert not MODEL_CHANGES.search(s), p


NETWORK = re.compile(r"\b(urllib\w*|httplib|http\.client|requests|socket|WebClient|HttpClient|WebRequest|ftplib)\b")


def test_no_network():
    for p, s in sources():
        code = "\n".join(l for l in s.splitlines() if not l.strip().startswith("#"))
        assert not NETWORK.search(code), p


class Py27(ast.NodeVisitor):
    def __init__(self, path):
        self.path = path

    def bad(self, node, what):
        raise AssertionError("%s:%d uses %s (not in IronPython 2.7)" % (self.path, node.lineno, what))

    def visit_JoinedStr(self, n): self.bad(n, "an f-string")
    def visit_Nonlocal(self, n): self.bad(n, "nonlocal")
    def visit_YieldFrom(self, n): self.bad(n, "yield from")
    def visit_AsyncFunctionDef(self, n): self.bad(n, "async")
    def visit_Await(self, n): self.bad(n, "await")
    def visit_NamedExpr(self, n): self.bad(n, ":=")
    def visit_AnnAssign(self, n): self.bad(n, "a type annotation")

    def visit_FunctionDef(self, n):
        a = n.args
        if a.kwonlyargs or getattr(a, "posonlyargs", None):
            self.bad(n, "keyword-only or positional-only arguments")
        if n.returns or any(x.annotation for x in a.args):
            self.bad(n, "a type annotation")
        self.generic_visit(n)

    def visit_Starred(self, n):
        if isinstance(getattr(n, "ctx", None), ast.Store):
            self.bad(n, "a starred assignment")
        self.generic_visit(n)

    def visit_Call(self, n):
        for k in n.keywords:
            if k.arg in ("exist_ok", "encoding") and isinstance(n.func, ast.Attribute) and \
                    n.func.attr in ("makedirs",):
                self.bad(n, "makedirs(%s=...)" % k.arg)
        if isinstance(n.func, ast.Name) and n.func.id == "open" and \
                any(k.arg == "encoding" for k in n.keywords):
            self.bad(n, "open(encoding=...), use io.open")
        self.generic_visit(n)


def test_ironpython_27_syntax():
    for p, s in sources():
        Py27(p).visit(ast.parse(s))


REMOVERS = re.compile(r"os\.remove|os\.unlink|shutil\.rmtree|os\.rmdir")
ALLOWED_REMOVE = {"lib/crashdetector/log.py",        # its own log file
                  "lib/crashdetector/report.py",     # its own cache file
                  "lib/crashdetector/watch.py",      # its own state files
                  "lib/crashdetector/snapshots.py",  # snapshots inside its own folder
                  "lib/crashdetector/safeflow.py",   # old safe copies inside its own folder
                  "lib/crashdetector/tidy.py"}       # its own cache backups, after a confirm


def test_files_only_removed_where_allowed():
    for p, s in sources():
        if REMOVERS.search(s):
            assert p in ALLOWED_REMOVE, p


def test_links_only_switched_off_in_a_copy():
    """WriteTransmissionData changes a file on disk: only Open safely may call
    it, and only on the copy it just made."""
    for p, s in sources():
        if "WriteTransmissionData" in s:
            assert p == "lib/crashdetector/safeflow.py", p
    flow = dict(sources())["lib/crashdetector/safeflow.py"]
    body = flow.split("def open_safely(")[1]
    assert "copy_with_progress(c[\"path\"], dest)" in body
    assert "unload_links(dest)" in body
    assert "unload_links(c[" not in body


def test_startup_doctor_only_renames_and_copies():
    """The Startup Doctor script never deletes and keeps a record of every change."""
    with io.open(os.path.join(ROOT, "tools", "StartupDoctor.ps1"), encoding="ascii") as f:
        ps = f.read()
    code = "\n".join(l for l in ps.splitlines() if not l.strip().startswith("#"))
    assert not re.search(r"\b(Remove-Item|rmdir|del |rd |Clear-Content|Format-)", code, re.I)
    assert "Invoke-WebRequest" not in code and "Net.WebClient" not in code
    assert "CollaborationCache" not in code and ".rvt" not in code    # never near models
    assert "Add-Record" in ps and "Undo-Step" in ps
