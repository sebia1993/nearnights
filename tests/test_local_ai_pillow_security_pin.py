"""Keep the app on the Pillow security-fixed baseline (GHSA-v9pv-5gc8-w2m6)."""
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from studio.local_ai.build_dependencies import BUILD_DEPENDENCY_PINS, inspect_build_dependencies


class PillowSecurityPinTests(unittest.TestCase):
    def test_patched_pillow_pin(self):
        self.assertEqual(BUILD_DEPENDENCY_PINS['Pillow'], '13.0.0')

    def test_previous_affected_pillow_is_rejected(self):
        def lookup(name):
            version = '12.3.0' if name == 'Pillow' else BUILD_DEPENDENCY_PINS[name]
            return SimpleNamespace(version=version, metadata={})
        with patch('studio.local_ai.build_dependencies.distribution', side_effect=lookup):
            with self.assertRaisesRegex(ValueError, 'Pillow'):
                inspect_build_dependencies()

    def test_requirements_pin_matches_build_guard(self):
        root = Path(__file__).resolve().parents[1]
        lines = (root / 'requirements-local-ai.txt').read_text(encoding='utf-8').splitlines()
        pins = dict(line.split('==', 1) for line in lines if '==' in line and not line.startswith('#'))
        self.assertEqual(pins['Pillow'], BUILD_DEPENDENCY_PINS['Pillow'])
        self.assertEqual(pins['Pillow'], '13.0.0')
