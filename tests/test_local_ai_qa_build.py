import hashlib
from pathlib import Path
import struct
import tempfile
import unittest

from studio.local_ai.qa_build import EXE_NAME, RESOURCES, build_command, inspect_exe


class QABuildTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / 'source with spaces'
        self.root.mkdir()
        self.run = self.root.parent / 'QA run'
        self.run.mkdir()
        self.python = self.root.parent / 'python.exe'
        self.python.touch()
        for path, _ in RESOURCES + (('studio/__main__.py', ''),):
            file = self.root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text('fixture', encoding='utf-8')

    def test_only_fixed_application_resources(self):
        cmd = build_command(self.root, self.run, self.python)
        self.assertEqual(cmd[:3], [str(self.python), '-m', 'PyInstaller'])
        self.assertIn('--onefile', cmd)
        self.assertIn('--windowed', cmd)
        self.assertEqual(cmd[cmd.index('--name') + 1] + '.exe', EXE_NAME)
        data = [cmd[i+1] for i, x in enumerate(cmd) if x == '--add-data']
        self.assertEqual(data, [f'{self.root / src}:{dst}' for src, dst in RESOURCES])
        self.assertEqual(len(data), 4)
        self.assertFalse(any('safetensors' in x or 'ComfyUI' in x for x in cmd))
        self.assertEqual(cmd[-1], str(self.root / 'studio/__main__.py'))

    def test_resources_resolve_from_external_spec_directory(self):
        cmd = build_command(self.root, self.run, self.python)
        spec = Path(cmd[cmd.index('--specpath') + 1])
        self.assertFalse(spec.is_relative_to(self.root))
        data = [cmd[i+1] for i, arg in enumerate(cmd) if arg == '--add-data']
        for value, (source, dest) in zip(data, RESOURCES, strict=True):
            suffix = ':' + dest
            self.assertTrue(value.endswith(suffix))
            absolute = Path(value[:-len(suffix)])
            self.assertTrue(absolute.is_absolute())
            self.assertEqual(spec / absolute, self.root / source)
            self.assertTrue((spec / absolute).is_file())
        self.assertTrue(Path(cmd[-1]).is_absolute())
        self.assertTrue((spec / cmd[-1]).is_file())

    def test_missing_template_rejected_before_build(self):
        (self.root / 'studio/local_ai/workflows/sdxl-text-to-image.json').unlink()
        with self.assertRaises(ValueError):
            build_command(self.root, self.run, self.python)

    def test_inside_source_or_nonempty_output_rejected(self):
        inside = self.root / 'dist'
        inside.mkdir()
        with self.assertRaises(ValueError):
            build_command(self.root, inside, self.python)
        (self.run / 'old.exe').touch()
        with self.assertRaises(ValueError):
            build_command(self.root, self.run, self.python)

    def exe(self, machine=0x8664, magic=0x20b):
        p = self.run / EXE_NAME
        raw = bytearray(512)
        raw[:2] = b'MZ'
        struct.pack_into('<I', raw, 60, 128)
        raw[128:132] = b'PE\0\0'
        struct.pack_into('<H', raw, 132, machine)
        struct.pack_into('<H', raw, 148, 240)
        struct.pack_into('<H', raw, 152, magic)
        p.write_bytes(raw)
        return p, bytes(raw)

    def test_x64_pe_hash_and_size(self):
        p, raw = self.exe()
        self.assertEqual(inspect_exe(p), {'filename': EXE_NAME,
                         'size_bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()})

    def test_x86_or_non_pe_rejected(self):
        p, _ = self.exe(machine=0x14c, magic=0x10b)
        with self.assertRaises(ValueError):
            inspect_exe(p)
        p.write_bytes(b'MZ')
        with self.assertRaises(ValueError):
            inspect_exe(p)


if __name__ == '__main__':
    unittest.main()
