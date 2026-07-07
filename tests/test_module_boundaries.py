import pathlib
import subprocess
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class ModuleBoundaryTests(unittest.TestCase):
    def test_module_boundary_guard_passes(self):
        completed = subprocess.run(
            [sys.executable, "scripts/check_module_boundaries.py"],
            cwd=ROOT,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )

        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertIn("module boundary check passed", completed.stdout)


if __name__ == "__main__":
    unittest.main()
