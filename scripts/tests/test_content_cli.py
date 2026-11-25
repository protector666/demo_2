import subprocess
import sys
import unittest
from pathlib import Path


class ContentCliTests(unittest.TestCase):
    def test_help_does_not_enter_fitting(self):
        root = Path(__file__).resolve().parents[2]
        result = subprocess.run([sys.executable, str(root / "scripts/run_content.py"), "--help"],
            cwd=root, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0)
        self.assertIn("usage:", result.stdout)
        self.assertNotIn('"phase": "fit"', result.stdout)

    def test_unknown_flags_fail_before_fitting(self):
        root = Path(__file__).resolve().parents[2]
        result = subprocess.run([sys.executable, str(root / "scripts/run_content.py"), "--seed", "7"],
            cwd=root, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 2)
        self.assertNotIn('"phase": "fit"', result.stdout)
