"""Task 6 CLI contract; also exercised with real Blender in CI."""
import subprocess
import sys
import unittest


class PromptSmokeCliTests(unittest.TestCase):
    def test_prompt_smoke_option_and_required_paths(self):
        help_result = subprocess.run([sys.executable, "-m", "studio", "--help"],
                                     capture_output=True, text=True, timeout=30)
        self.assertEqual(help_result.returncode, 0, help_result.stderr)
        self.assertIn("--smoke-prompt", help_result.stdout)
        result = subprocess.run([sys.executable, "-m", "studio", "--smoke-prompt"],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 2)
        self.assertIn("--blender and --output required", result.stderr)


if __name__ == "__main__":
    unittest.main()
