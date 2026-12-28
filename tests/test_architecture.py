"""Exercise the local dependency graph without importing clients or running a scan."""

import ast
import subprocess
import sys
import unittest
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]


def local_imports(path):
    """Include conditional and function-local imports, in both supported forms."""
    for node in ast.walk(ast.parse(path.read_bytes(), filename=str(path))):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom):
            if node.module in (None, "scripts", "method"):
                for alias in node.names:
                    yield alias.name
            else:
                yield node.module


class ArchitectureTests(unittest.TestCase):
    def test_project_modules_have_acyclic_imports(self):
        # The scripts directory is also importable without a package prefix.
        paths = [
            p
            for folder in (BASE, BASE / "scripts", BASE / "method")
            for p in folder.glob("*.py")
            if not p.name.startswith(("test_", "__"))
        ]
        modules = {p.stem for p in paths}
        graph = TopologicalSorter()
        for path in paths:
            deps = {
                name.removeprefix("scripts.").removeprefix("method.")
                for name in local_imports(path)
            }
            graph.add(path.stem, *(deps & modules))
        try:
            graph.prepare()
        except CycleError as error:
            self.fail("Circular imports: " + " -> ".join(error.args[1]))

    def test_doctor_verifies_before_loading_project_scripts(self):
        # Run in a fresh interpreter. The test process has already imported run30.
        code = """
import sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
import doctor
class VerifyBoundary(Exception):
    pass
def stop():
    raise VerifyBoundary
doctor.verify = stop
try:
    doctor.main(["papers"])
except VerifyBoundary:
    scripts = {p.stem for p in Path("scripts").glob("*.py")}
    loaded = {m.removeprefix("scripts.") for m in sys.modules}
    assert not scripts.intersection(loaded), scripts.intersection(loaded)
else:
    raise AssertionError("Skipped release verification")
"""
        subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-c", code],
            cwd=BASE,
            check=True,
            timeout=30,
        )
