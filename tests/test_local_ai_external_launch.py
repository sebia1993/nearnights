import unittest
from unittest.mock import patch, Mock

from studio.local_ai.external_launch import child_environment, external_dll_scope


class ExternalLaunchTests(unittest.TestCase):
    bundle = r'C:\Temp\_MEI123'

    def test_child_environment_removes_only_bundle_paths(self):
        env = {'Path': r'C:\Windows;"c:\temp\_mei123\lib";C:\Temp\_MEI123;C:\Temp\_MEI123-other;D:\Python',
               'OTHER': 'unchanged'}
        with patch('studio.local_ai.external_launch._bundle_root', return_value=self.bundle):
            child = child_environment(env)
        self.assertEqual(child['Path'], r'C:\Windows;C:\Temp\_MEI123-other;D:\Python')
        self.assertEqual(child['OTHER'], 'unchanged')
        self.assertIn('"c:', env['Path'])

    def test_source_environment_unchanged(self):
        env = {'PATH': '/bin:/usr/bin'}
        with patch('studio.local_ai.external_launch._bundle_root', return_value=None), patch('studio.local_ai.external_launch._dll_api') as api:
            self.assertEqual(child_environment(env), env)
            with external_dll_scope():
                pass
            api.assert_not_called()

    def test_reset_and_restore_on_success_and_spawn_error(self):
        for fail in (False, True):
            with self.subTest(fail=fail), patch('studio.local_ai.external_launch._bundle_root', return_value=self.bundle), patch('studio.local_ai.external_launch._dll_api') as api:
                get, set_directory = Mock(return_value=self.bundle), Mock()
                api.return_value = get, set_directory
                try:
                    with external_dll_scope():
                        set_directory.assert_called_once_with(None)
                        if fail:
                            raise OSError('spawn failed')
                except OSError:
                    self.assertTrue(fail)
                self.assertEqual([c.args for c in set_directory.call_args_list], [(None,), (self.bundle,)])

    def test_reset_failure_prevents_launch(self):
        with patch('studio.local_ai.external_launch._bundle_root', return_value=self.bundle), patch('studio.local_ai.external_launch._dll_api') as api:
            api.return_value = Mock(return_value=self.bundle), Mock(side_effect=OSError('reset failed'))
            with self.assertRaises(OSError), external_dll_scope():
                self.fail('must not launch')

    def test_restore_failure_is_not_silenced(self):
        with patch('studio.local_ai.external_launch._bundle_root', return_value=self.bundle), patch('studio.local_ai.external_launch._dll_api') as api:
            api.return_value = Mock(return_value=self.bundle), Mock(side_effect=[None, OSError('restore failed')])
            with self.assertRaises(OSError), external_dll_scope():
                pass

    def test_other_dll_directory_not_overwritten(self):
        with patch('studio.local_ai.external_launch._bundle_root', return_value=self.bundle), patch('studio.local_ai.external_launch._dll_api') as api:
            for original in ('', r'D:\Python'):
                setter = Mock()
                api.return_value = Mock(return_value=original), setter
                with external_dll_scope():
                    pass
                setter.assert_not_called()
