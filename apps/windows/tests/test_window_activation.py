import sys
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from window_activation import Activation, REQUEST_TTL_MS, window_owner


class ActivationTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.now = 100000
        self.activation = Activation(tmp.name, lambda: self.now)

    def test_two_clicks_use_latest_and_generic_click_restores_only(self):
        self.activation.post(17)
        self.activation.post(23)
        self.assertEqual((True, 23), self.activation.take())
        self.assertEqual((False, None), self.activation.take())
        self.activation.post(None)
        self.assertEqual((True, None), self.activation.take())

    def test_expired_malformed_and_non_numeric_requests_are_not_dispatched(self):
        self.activation.post(17)
        self.now += REQUEST_TTL_MS + 1
        self.assertEqual((False, None), self.activation.take())
        for invalid in (b"not-json", b"[100000,true]", b"[100000,9007199254740992]"):
            self.now = 100000
            self.activation.request.write_bytes(invalid)
            self.assertEqual((False, None), self.activation.take())
        with self.assertRaises(ValueError):
            self.activation.post(True)

    @unittest.skipUnless(sys.platform == 'win32', 'requires Win32 named mutexes')
    def test_named_mutex_rejects_second_owner_and_releases(self):
        queue = Queue()

        def contend():
            with window_owner() as owns:
                queue.put(owns)

        mutex = 'Local\\TomatoPiMessage.Window.Test.' + uuid.uuid4().hex
        with patch('window_activation.MUTEX', mutex):
            with window_owner() as owns:
                self.assertTrue(owns)
                thread = Thread(target=contend, daemon=True)
                thread.start()
                self.assertFalse(queue.get(timeout=3))
                thread.join(timeout=3)
            with window_owner() as owns:
                self.assertTrue(owns)
