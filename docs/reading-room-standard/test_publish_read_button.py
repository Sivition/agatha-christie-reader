"""Offline tests; urllib is mocked, no Telegram requests or real credentials."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import publish_read_button as publisher

CHAT = -1001234567890
BOT_ID = 1234567890
BOT = 'TestReaderBot'
CHANNEL = 'TestReaderChannel'
URL = 'https://t.me/' + BOT + '?startapp'
MARKUP = {'inline_keyboard': [[{'text': 'Читать', 'url': URL}]]}

class FakeTelegram:
    def __init__(self):
        self.calls = []
        self.me = {'id': BOT_ID, 'username': BOT}
        self.chat = {'id': CHAT, 'type': 'channel', 'username': CHANNEL}
        self.member = {'status': 'administrator', 'can_post_messages': True, 'can_edit_messages': True}
        self.post = None
        self.fail_send = False
        self.fail_pin = False
        self.bad_markup = False
        self.bad_verify = False

    def urlopen(self, req, timeout):
        method = req.full_url.rsplit('/', 1)[-1]
        params = json.loads(req.data)
        self.calls.append(method)
        if method == 'getMe': result = self.me
        elif method == 'getChat': result = self.chat
        elif method == 'getChatMember': result = self.member
        elif method == 'sendMessage':
            if self.fail_send: raise OSError('simulated uncertain send')
            assert params['chat_id'] == CHAT and params['disable_notification'] is True
            assert params['reply_markup'] == MARKUP
            self.post = {'message_id': 123, 'reply_markup': {} if self.bad_markup else params['reply_markup']}
            result = self.post
        elif method == 'pinChatMessage':
            if self.fail_pin: raise OSError('simulated pin failure')
            assert params['message_id'] == 123 and params['chat_id'] == CHAT
            if not self.bad_verify: self.chat['pinned_message'] = self.post
            result = True
        else: raise AssertionError('Unexpected method: ' + method)
        return io.BytesIO(json.dumps({'ok': True, 'result': result}).encode())

class TestPublisher(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.receipt = Path(self.tmp.name) / 'receipt.json'
        self.api = FakeTelegram()

    def run_script(self, apply=True, token=None):
        args = ['publish_read_button.py', '--channel', CHANNEL, '--chat-id='+str(CHAT), '--bot', BOT, '--author', 'Тестовый автор', '--receipt', str(self.receipt)]
        if apply: args.append('--apply')
        # Deliberately fake local test value, never transmitted: urlopen is patched.
        env = {'READING_ROOM_TOKEN': str(BOT_ID)+':TEST_ONLY' if token is None else token}
        out = io.StringIO()
        with patch.dict(os.environ, env), patch('sys.argv', args), patch.object(publisher.urllib.request, 'urlopen', self.api.urlopen), contextlib.redirect_stdout(out):
            publisher.main()
        return out.getvalue()

    def test_preflight_no_write(self):
        self.assertIn('PREFLIGHT OK', self.run_script(False))
        self.assertFalse(self.receipt.exists())
        self.assertNotIn('sendMessage', self.api.calls)

    def test_success_and_repeat(self):
        self.assertIn('SUCCESS', self.run_script())
        self.assertIn('already pinned', self.run_script())
        self.assertEqual(self.api.calls.count('sendMessage'), 1)
        self.assertEqual(self.api.calls.count('pinChatMessage'), 1)
        self.assertNotIn('TEST_ONLY', self.receipt.read_text())

    def test_wrong_bot(self):
        self.api.me['username'] = 'OtherBot'
        with self.assertRaisesRegex(SystemExit, 'Wrong bot'): self.run_script()
        self.assertNotIn('sendMessage', self.api.calls)

    def test_wrong_channel(self):
        self.api.chat['id'] = CHAT-1
        with self.assertRaisesRegex(SystemExit, 'Wrong target'): self.run_script()
        self.assertNotIn('sendMessage', self.api.calls)

    def test_missing_rights(self):
        self.api.member['can_edit_messages'] = False
        with self.assertRaisesRegex(SystemExit, 'rights'): self.run_script()
        self.assertNotIn('sendMessage', self.api.calls)

    def test_existing_unrelated_pin(self):
        self.api.chat['pinned_message'] = {'message_id': 99}
        with self.assertRaisesRegex(SystemExit, 'Another pinned'): self.run_script()
        self.assertNotIn('sendMessage', self.api.calls)

    def test_uncertain_send_blocks_duplicate(self):
        self.api.fail_send = True
        with self.assertRaisesRegex(SystemExit, 'sendMessage'): self.run_script()
        self.api.fail_send = False
        with self.assertRaisesRegex(SystemExit, 'Previous send uncertain'): self.run_script()
        self.assertEqual(self.api.calls.count('sendMessage'), 1)

    def test_pin_failure_resumes_existing_post(self):
        self.api.fail_pin = True
        with self.assertRaisesRegex(SystemExit, 'pinChatMessage'): self.run_script()
        self.api.fail_pin = False
        self.assertIn('SUCCESS', self.run_script())
        self.assertEqual(self.api.calls.count('sendMessage'), 1)

    def test_bad_markup_not_pinned_or_resent(self):
        self.api.bad_markup = True
        with self.assertRaisesRegex(SystemExit, 'button not confirmed'): self.run_script()
        with self.assertRaisesRegex(SystemExit, 'Previous send uncertain'): self.run_script()
        self.assertEqual(self.api.calls.count('sendMessage'), 1)
        self.assertNotIn('pinChatMessage', self.api.calls)

    def test_verification_failure(self):
        self.api.bad_verify = True
        with self.assertRaisesRegex(SystemExit, 'verification failed'): self.run_script()
        self.api.bad_verify = False
        self.assertIn('SUCCESS', self.run_script())
        self.assertEqual(self.api.calls.count('sendMessage'), 1)

    def test_empty_token(self):
        with self.assertRaisesRegex(SystemExit, 'No valid token'): self.run_script(token='')
        self.assertEqual(self.api.calls, [])

if __name__ == '__main__':
    unittest.main(verbosity=2)
