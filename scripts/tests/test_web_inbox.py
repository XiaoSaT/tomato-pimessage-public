from http.client import HTTPConnection
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from web_inbox import Credential, InboxError, history, make_server, pair, server_url


class WebInboxTest(unittest.TestCase):
    def setUp(self):
        self.cursors = []

        def history(after):
            self.cursors.append(after)
            if after == 3:
                raise InboxError(401, 'not_paired')
            return dict(events=[], latestSeq=after, oldestSeq=after + 1, hasMore=False, truncated=False)

        self.server = make_server(0, history)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.thread.join, 2)
        self.addCleanup(self.server.shutdown)

    def request(self, path, headers=None, method='GET'):
        connection = HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
        try:
            connection.request(method, path, headers=headers or {})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def test_home_and_assets(self):
        status, headers, body = self.request('/')
        self.assertEqual(status, 200)
        self.assertIn('Pi 消息中心'.encode(), body)
        self.assertEqual(headers['Cache-Control'], 'no-store')
        self.assertIn("frame-ancestors 'none'", headers['Content-Security-Policy'])
        for asset in ('/inbox.js', '/styles.css', '/icon.svg'):
            self.assertEqual(self.request(asset)[0], 200, asset)
        self.assertEqual(self.request('/server.py')[0], 404)

    def test_page_request_and_auth_failure(self):
        headers = {'X-Pi-Inbox': '1', 'Sec-Fetch-Site': 'same-origin'}
        status, _, body = self.request('/api/events?after=123', headers)
        self.assertEqual((status, json.loads(body)['latestSeq']), (200, 123))
        status, _, body = self.request('/api/events?after=3', headers)
        self.assertEqual((status, json.loads(body)), (401, {'error': 'not_paired'}))
        self.assertEqual(self.cursors, [123, 3])

    def test_rejects_nonlocal_requests_and_writes(self):
        for headers in (
            {}, {'X-Pi-Inbox': '1', 'Host': 'not-local.example'},
            {'X-Pi-Inbox': '1', 'Sec-Fetch-Site': 'cross-site'},
            {'X-Pi-Inbox': '1', 'Origin': 'https://not-local.example'},
        ):
            self.assertEqual(self.request('/api/events', headers)[0], 403)
        self.assertEqual(self.request('/api/events', method='POST')[0], 501)
        self.assertEqual(self.request('/api/events', method='OPTIONS')[0], 501)
        self.assertEqual(self.cursors, [])

    def test_rejects_invalid_cursors(self):
        for query in ('after=-1', 'after=0&limit=100', 'after=9007199254740992', 'after=', 'next=1'):
            self.assertEqual(self.request('/api/events?' + query, {'X-Pi-Inbox': '1'})[0], 400)
        self.assertEqual(self.cursors, [])

    def test_missing_credential(self):
        with TemporaryDirectory() as directory, patch.object(Credential, 'path', return_value=Path(directory) / 'missing' / 'credential'):
            with self.assertRaises(InboxError) as error:
                Credential.load()
        self.assertEqual((error.exception.status, error.exception.code), (401, 'not_paired'))

    def test_url_normalization_and_validation(self):
        base = 'https://notify.example.com:8443/pi-notify/'
        for address in (base, ' https://notify.example.com:8443 ', 'https://notify.example.com:8443/pi-notify'):
            self.assertEqual(server_url(address), base)
        for address in ('', 'http://notify.example.com', 'https://user@notify.example.com',
                        'https://notify.example.com/#', 'https://notify.example.com/?',
                        'https://notify.example.com/wrong', 'https://notify.example.com:0'):
            with self.assertRaises(ValueError, msg=address):
                server_url(address)

    def test_web_pair_stores_the_matching_server_and_token(self):
        base = 'https://notify.example.com/pi-notify/'
        token = 's' * 43
        code = 'c' * 24
        with TemporaryDirectory() as directory:
            location = Path(directory) / 'private' / 'credential'
            with patch.object(Credential, 'path', return_value=location), patch('web_inbox.upstream') as upstream:
                upstream.side_effect = [dict(role='subscriber', token=token), dict(events=[])]
                pair('https://notify.example.com', code)
                upstream.assert_called_once_with(base, 'v1/pair', body={'code': code})
                self.assertEqual(Credential.load(), Credential(base, token))
                self.assertEqual(history(7), dict(events=[]))
                upstream.assert_called_with(base, 'v1/events?after=7&limit=100', token=token)
