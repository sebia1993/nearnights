"""Task 7 RED: release-version contract; no production changes in this commit."""
import subprocess
import sys
import unittest

from studio import __version__


class ReleaseVersionTests(unittest.TestCase):
    def test_release_version(self):
        self.assertEqual(__version__, "0.2.0")

    def test_source_cli_version(self):
        result = subprocess.run([sys.executable, "-m", "studio", "--version"],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "NearNights Stock Image Studio 0.2.0")


if __name__ == "__main__":
    unittest.main()
