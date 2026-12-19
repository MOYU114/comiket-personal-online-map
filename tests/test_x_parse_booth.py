import io
import json
import subprocess
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import Mock, patch

from backend.server import ComiketRequestHandler
from backend.x_fetcher import parse_comiket_metadata


class TestXParse(unittest.TestCase):
    def test_golden(self):
        fixtures = json.loads(Path('tests/fixtures/x_golden.json').read_text())
        fixtures.append([fixtures[1][0] + '\n' + fixtures[0][0], *fixtures[1][1:]])
        script = '''
const parser = require('./static/core/x_parser.js');
const config = require('./data/event_config.json');
const vectors = JSON.parse(require('fs').readFileSync(0, 'utf8'));
console.log(JSON.stringify(vectors.map(([text]) => parser.parseComiketMetadata(text, '', '', config))));
'''
        results = json.loads(subprocess.check_output(['node', '-e', script], input=json.dumps(fixtures), text=True))
        for (text, booth, circle), result in zip(fixtures, results):
            with self.subTest(text=text):
                meta = parse_comiket_metadata(text)
                self.assertEqual((meta['booth'], meta['circle'], meta['day']), (booth, circle, 1))
                if booth.startswith('東1'):
                    self.assertEqual((meta['hall'], meta['map_id']), ('東1', 'e123'))
                if booth == '西1 あ-12a':
                    self.assertEqual((meta['hall'], meta['map_id'], meta['resolved']), ('西1', 'w12', None))
                self.assertEqual(result, {key: meta[key] for key in result})

    def test_source_order(self):
        self.assertEqual(parse_comiket_metadata('東7 A10b', '東1 ア31ab')['hall'], '東7')
        self.assertEqual(parse_comiket_metadata('', '東1 ア31ab', '東7 A10b')['hall'], '東1')

    def test_endpoint_errors(self):
        for error, status, message in [
            (urllib.error.HTTPError('', 404, '', {}, io.BytesIO()), 422, '看不到这个账号'),
            (urllib.error.HTTPError('', 403, '', {}, io.BytesIO(b'User not found')), 422, '看不到这个账号'),
            (TimeoutError(), 504, '暂时连不上'), (urllib.error.URLError('offline'), 504, '暂时连不上'),
        ]:
            request = Mock(path='/api/x/parse')
            request._require_user.return_value = {'id': 'test'}
            request._read_json_body.return_value = {'url': '@fixture'}
            with patch('urllib.request.urlopen', side_effect=error):
                ComiketRequestHandler.do_POST(request)
            payload, actual = request._send_json.call_args.args
            self.assertEqual(actual, status)
            self.assertIn(message, payload['error'])
            self.assertIn('code', payload)
