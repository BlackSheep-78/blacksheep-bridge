"""AT-API-0014 — Message boundaries."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0014_message_boundaries(self):
        for message in ('', 'a' * 1000, 'é' * 500, '雪' * 333 + 'a'):
            with self.subTest(bytes=len(message.encode('utf-8'))):
                self.verified_echo('echo', message)
        for message in ('a' * 1001, 'é' * 501):
            with self.subTest(rejected_bytes=len(message.encode('utf-8'))):
                self.rejected(*self.request(query={'test': 'echo', 'message': message}), 400)
