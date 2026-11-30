"""Regression for the PyInstaller GHSA-9fxf-4qw3-ghmr build pin."""
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from studio.local_ai.build_dependencies import BUILD_DEPENDENCY_PINS, inspect_build_dependencies


class SecurityPinTests(unittest.TestCase):
    def test_patched_build_pin(self):
        self.assertEqual(BUILD_DEPENDENCY_PINS['PyInstaller'], '6.22.1')

    def test_previous_affected_build_version_is_rejected(self):
        def lookup(name):
            version = '6.11.1' if name == 'PyInstaller' else BUILD_DEPENDENCY_PINS[name]
            return SimpleNamespace(version=version, metadata={})
        with patch('studio.local_ai.build_dependencies.distribution', side_effect=lookup):
            with self.assertRaisesRegex(ValueError, 'PyInstaller'):
                inspect_build_dependencies()

    def test_requirements_pin_matches_runtime_guard(self):
        root = Path(__file__).resolve().parents[1]
        lines = (root / 'requirements-local-ai-build.txt').read_text(encoding='utf-8').splitlines()
        pins = dict(line.split('==', 1) for line in lines if '==' in line and not line.startswith('#'))
        self.assertEqual(pins['PyInstaller'], BUILD_DEPENDENCY_PINS['PyInstaller'])
        self.assertEqual(pins['PyInstaller'], '6.22.1')
