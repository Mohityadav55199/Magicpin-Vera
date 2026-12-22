import io
import json
import unittest
from urllib.error import HTTPError
from unittest.mock import patch

from vera.groq_transport import GroqAPIError, preflight, request_json


class GroqTransportTests(unittest.TestCase):
    def test_app_header(self):
        with patch('vera.groq_transport.urlopen', return_value=io.BytesIO(b'{"ok":true}')) as opener:
            self.assertEqual(request_json('mock-key', '/models'), {'ok': True})
            req = opener.call_args.args[0]
            self.assertEqual(req.get_header('User-agent'), 'VeraChallenge/0.3')
            self.assertEqual(req.get_method(), 'GET')

    def test_forbidden_diagnostic_redacts_secret(self):
        key = 'gsk_fake_test_secret'
        body = json.dumps({'error': {'message': f'Access denied for {key}'}}).encode()
        err = HTTPError('https://api.groq.com/openai/v1/models', 403, 'Forbidden', {}, io.BytesIO(body))
        with patch('vera.groq_transport.urlopen', side_effect=err):
            with self.assertRaises(GroqAPIError) as raised:
                request_json(key, '/models')
            self.assertEqual(raised.exception.status, 403)
            self.assertIn('Access denied', str(raised.exception))
            self.assertNotIn(key, str(raised.exception))

    def test_cloudflare_diagnostic(self):
        err = HTTPError('https://api.groq.com/openai/v1/models', 403, 'Forbidden', {}, io.BytesIO(b'<html>Cloudflare error code 1010</html>'))
        with patch('vera.groq_transport.urlopen', side_effect=err):
            with self.assertRaisesRegex(GroqAPIError, 'Cloudflare error 1010'):
                request_json('mock-key', '/models')

    def test_preflight(self):
        model = 'openai/gpt-oss-120b'
        replies = [{'data': [{'id': model}]}, {'choices': [{'message': {'content': '{"ready": true}'}}]}]
        with patch('vera.groq_transport.request_json', side_effect=replies) as call:
            preflight('mock-key', model)
            self.assertEqual(call.call_count, 2)


if __name__ == '__main__':
    unittest.main()
