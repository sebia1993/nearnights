import unittest

from studio.local_ai.engine_json import decode_engine_object


class EngineJsonTests(unittest.TestCase):
    def test_valid_nested_unicode_and_numbers(self):
        self.assertEqual(decode_engine_object('{"model":"한글","values":[1,2.5,true,null,{}]}'),
                         {'model': '한글', 'values': [1, 2.5, True, None, {}]})

    def test_duplicate_top_level_queue_key_rejected(self):
        with self.assertRaises(ValueError):
            decode_engine_object(b'{"queue_pending":[1],"queue_pending":[],"queue_running":[]}')

    def test_duplicate_nested_or_escaped_key_rejected(self):
        for raw in ('{"history":{"id":1,"id":2}}', '{"a":1,"\\u0061":2}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                decode_engine_object(raw)

    def test_nonfinite_numbers_rejected(self):
        for number in ('NaN', 'Infinity', '-Infinity', '1e999', '-1e999'):
            with self.subTest(number=number), self.assertRaises(ValueError):
                decode_engine_object('{"value":'+number+'}')

    def test_malformed_and_nonobject_rejected(self):
        for raw in ('{broken', '[]', 'null', b'\xff'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                decode_engine_object(raw)

    def test_deeply_nested_response_becomes_value_error(self):
        with self.assertRaises(ValueError):
            decode_engine_object('{"a":'+'['*10000+'0'+']'*10000+'}')
