"""AT-API-0011 — Get echo."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0011_get_echo(self):
        self.verified_echo('echo', 'George & Sophie: café + ação / 雪')
