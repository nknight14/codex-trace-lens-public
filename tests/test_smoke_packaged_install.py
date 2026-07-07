import importlib.util
import signal
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "smoke_packaged_install.py"
SPEC = importlib.util.spec_from_file_location("smoke_packaged_install", SCRIPT)
smoke = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(smoke)


class FakeProcess:
    pid = 12345

    def poll(self):
        return None

    def wait(self, timeout):
        return 0


class PackagedInstallSmokeTests(unittest.TestCase):
    def test_terminate_process_tree_uses_taskkill_on_windows(self):
        with mock.patch.object(smoke.os, "name", "nt"), mock.patch.object(smoke.subprocess, "run") as run:
            smoke.terminate_process_tree(FakeProcess())

        run.assert_called_once()
        self.assertEqual(run.call_args.args[0][:4], ["taskkill", "/PID", "12345", "/T"])
        self.assertIn("/F", run.call_args.args[0])

    def test_terminate_process_tree_uses_process_group_on_posix(self):
        with mock.patch.object(smoke.os, "name", "posix"), mock.patch.object(smoke.os, "killpg", create=True) as killpg:
            smoke.terminate_process_tree(FakeProcess())

        killpg.assert_called_once_with(12345, signal.SIGTERM)


if __name__ == "__main__":
    unittest.main()
