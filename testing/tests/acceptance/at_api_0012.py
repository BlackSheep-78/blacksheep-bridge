"""AT-API-0012 — Html view."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0012_html_view(self):
        status, page = self.request(query={'view': 'html'}, html=True)
        self.assertEqual(status, 200)
        self.assertIn('Bridge diagnostics', page)
        parser = DetailsParser()
        parser.feed(page)
        self.assertEqual(json.loads(''.join(parser.parts))['api'], 'Blacksheep Bridge')
        message = '<script id="acceptance-probe">not executable</script>& café'
        status, page = self.request(query={'view': 'html', 'test': 'echo', 'message': message}, html=True)
        self.assertEqual(status, 200)
        self.assertNotIn(message, page)
        parser = DetailsParser()
        parser.feed(page)
        self.assertEqual(json.loads(''.join(parser.parts))['message'], message)
