"""Indicators may import crude_dashboard.core only, never each other; the dashboard imports core and itself only."""
import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "crude_dashboard"
INDICATORS = SRC / "indicators"


def imported_modules(path: Path, text: str | None = None):
    """Every module a file imports; for `from X import y` both X and X.y (y may be a module)."""
    tree = ast.parse(path.read_text() if text is None else text, filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                # relative import: resolve against the file's package
                pkg = path.relative_to(SRC.parent).parent.parts
                base = ".".join(pkg[: len(pkg) - (node.level - 1)] + ((node.module,) if node.module else ()))
            elif node.module:
                base = node.module
            else:
                continue
            yield base
            for alias in node.names:
                yield f"{base}.{alias.name}"


def test_indicators_import_core_only():
    violations = []
    for ind_dir in [d for d in INDICATORS.iterdir() if d.is_dir() and not d.name.startswith("_")]:
        own = f"crude_dashboard.indicators.{ind_dir.name}"
        for py in ind_dir.rglob("*.py"):
            for mod in imported_modules(py):
                if not mod.startswith("crude_dashboard"):
                    continue
                if mod.startswith("crude_dashboard.core") or mod == own or mod.startswith(own + "."):
                    continue
                violations.append(f"{py.relative_to(SRC)} imports {mod}")
    assert not violations, violations


def test_core_does_not_import_indicators():
    for py in (SRC / "core").rglob("*.py"):
        for mod in imported_modules(py):
            assert not mod.startswith("crude_dashboard.indicators"), f"{py} imports {mod}"


DASHBOARD = SRC / "dashboard"


def test_dashboard_imports_core_and_itself_only():
    """The page reads output files; it never imports an indicator (A114, Max 19 Nov 2026)."""
    files = list(DASHBOARD.rglob("*.py"))
    assert files, "src/crude_dashboard/dashboard/ has no modules"
    violations = []
    for py in files:
        for mod in imported_modules(py):
            if not mod.startswith("crude_dashboard"):
                continue
            if mod.startswith("crude_dashboard.core") or mod == "crude_dashboard.dashboard" \
                    or mod.startswith("crude_dashboard.dashboard."):
                continue
            violations.append(f"{py.relative_to(SRC)} imports {mod}")
    assert not violations, violations


def test_core_and_indicators_do_not_import_dashboard():
    for py in list((SRC / "core").rglob("*.py")) + list(INDICATORS.rglob("*.py")):
        for mod in imported_modules(py):
            assert not mod.startswith("crude_dashboard.dashboard"), f"{py} imports {mod}"


def test_import_scan_sees_every_form():
    """SYNTHETIC sources: each form of importing the dashboard is seen (path is not read)."""
    fake = SRC / "core" / "fake.py"
    for text in ("from crude_dashboard import dashboard", "from .. import dashboard",
                 "import crude_dashboard.dashboard.model", "from crude_dashboard.dashboard.model import Card",
                 "from ..dashboard import model"):
        assert any(m.startswith("crude_dashboard.dashboard") for m in imported_modules(fake, text)), text
    assert not any(m.startswith("crude_dashboard.dashboard")
                   for m in imported_modules(fake, "from crude_dashboard.core import paths"))


# --- real-data tests live in test_real_*.py files only (public export X3, A122) ----------

TESTS = Path(__file__).resolve().parent
DATA_MARKERS = {"requires_pull", "requires_raw", "requires_processed", "requires_price"}
SKIPIF_ALLOWED: set = set()  # "path:line" of a skipif allowed outside test_real_*.py and conftest.py (none)


def _is_real(path: Path) -> bool:
    return path.name.startswith("test_real_")


def marker_uses(text: str) -> list:
    """(line, name) for every data-presence marker named in the source: used, imported or assigned."""
    out = []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Name) and node.id in DATA_MARKERS:
            out.append((node.lineno, node.id))
        elif isinstance(node, ast.Attribute) and node.attr in DATA_MARKERS:  # e.g. conftest.requires_raw
            out.append((node.lineno, node.attr))
        elif isinstance(node, ast.alias) and (node.asname or node.name) in DATA_MARKERS:
            out.append((getattr(node, "lineno", 0), node.asname or node.name))
    return out


def marker_definitions(text: str) -> list:
    """(line, name) for every assignment to a data-presence marker name."""
    return [(n.lineno, t.id) for n in ast.walk(ast.parse(text)) if isinstance(n, ast.Assign)
            for t in n.targets if isinstance(t, ast.Name) and t.id in DATA_MARKERS]


def skipif_uses(text: str) -> list:
    """Line of every `<anything>.skipif` (pytest.mark.skipif in any spelling)."""
    return [n.lineno for n in ast.walk(ast.parse(text)) if isinstance(n, ast.Attribute) and n.attr == "skipif"]


def _test_files():
    return [p for p in sorted(TESTS.rglob("*.py")) if p != Path(__file__).resolve()]


def test_data_markers_are_used_only_in_real_test_files():
    bad = [f"{p.relative_to(TESTS)}:{line} {name}" for p in _test_files()
           if not _is_real(p) and p.name != "conftest.py" for line, name in marker_uses(p.read_text())]
    assert not bad, bad


def test_data_markers_are_defined_only_in_conftest():
    bad = [f"{p.relative_to(TESTS)}:{line} {name}" for p in _test_files() if p.name != "conftest.py"
           for line, name in marker_definitions(p.read_text())]
    assert not bad, bad


def test_no_skipif_outside_real_test_files_and_conftest():
    bad = [f"{p.relative_to(TESTS)}:{line}" for p in _test_files() if not _is_real(p) and p.name != "conftest.py"
           for line in skipif_uses(p.read_text())]
    assert not [b for b in bad if b not in SKIPIF_ALLOWED], bad


def test_guard_scans_see_every_form():
    """SYNTHETIC sources: each way of using a marker or a skip condition is seen."""
    for text in ("@requires_pull\ndef test_x(): pass", "from .conftest import requires_raw",
                 "pytestmark = requires_processed", "from .x import y as requires_price",
                 "import pytest\nmarks = [requires_raw]",
                 "from . import conftest\n@conftest.requires_raw\ndef test_x(): pass"):
        assert marker_uses(text), text
    assert not marker_uses("from .conftest import requires_rawish, REAL_PULL\nPROCESSED_DIR = 1")
    assert marker_definitions("requires_price = pytest.mark.skipif(True, reason='x')") == [(1, "requires_price")]
    assert not marker_definitions("from .conftest import requires_price")
    for text in ("import pytest\npytestmark = pytest.mark.skipif(True, reason='x')",
                 "from pytest import mark\n@mark.skipif(True, reason='x')\ndef test_x(): pass"):
        assert skipif_uses(text), text
    assert not skipif_uses("import pytest\npytest.skip('runtime skip inside a test')")


def conftest_skipif_names(text: str) -> list:
    """(line, name) for every name assigned a skipif in a conftest source."""
    return [(n.lineno, t.id) for n in ast.walk(ast.parse(text))
            if isinstance(n, ast.Assign) and skipif_uses(ast.unparse(n.value))
            for t in n.targets if isinstance(t, ast.Name)]


def test_every_conftest_skipif_is_a_known_data_marker():
    """A new data-presence marker must be added to DATA_MARKERS, so the guards above cover it."""
    bad = [f"{p.relative_to(TESTS)}:{line} {name}" for p in _test_files() if p.name == "conftest.py"
           for line, name in conftest_skipif_names(p.read_text()) if name not in DATA_MARKERS]
    assert not bad, bad
    assert conftest_skipif_names("import pytest\nrequires_eia = pytest.mark.skipif(True, reason='x')") == [(2, "requires_eia")]
