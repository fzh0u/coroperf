"""Publication checks for the strict queue; no candidate programs are executed."""
from copy import deepcopy
from html.parser import HTMLParser
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import build_open_root_cause_review as legacy
import build_unfixed_open_issues as queue


ROOT = Path(__file__).resolve().parents[1]


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.h1 = 0
        self.ids = []
        self.archive_open = None

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        self.h1 += tag == 'h1'
        if 'id' in values:
            self.ids.append(values['id'])
        if values.get('id') == 'historical-investigations':
            self.archive_open = 'open' in values


class StrictQueueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((ROOT / 'data/unfixed-open-issues-20261206.json').read_text())
        cls.history = json.loads((ROOT / 'data/open-root-cause-review.json').read_text())

    def test_ineligible_or_unreviewed_case_stops_publication(self):
        changes = [dict(state='closed'), dict(associated_pull_requests=['/pull/1']),
                   dict(repair_pull_requests=['/pull/2']), dict(root_cause_confirmed=True),
                   dict(repair_found=True), dict(public_repair_validated=True),
                   dict(local_coroperf_verification_run=True), dict(complete_thread_review=False),
                   dict(public_input_available=False), dict(backend_route_documented=False)]
        for change in changes:
            with self.subTest(change=change):
                data = deepcopy(self.data)
                data['candidates'][0].update(change)
                with self.assertRaises(AssertionError):
                    queue.render(legacy.render(self.history, 'en'), data, 'en')

    def test_both_languages_preserve_history_but_show_only_strict_rows_first(self):
        for language in ('en', 'zh-CN'):
            with self.subTest(language=language):
                original = legacy.render(self.history, language)
                html = queue.render(original, self.data, language)
                top, archive = html.split('<details class="diagnosis-protocol" id="historical-investigations">', 1)
                self.assertEqual(top.count('<tr id="unfixed-'), len(self.data['candidates']))
                self.assertNotIn('dask/distributed #8644', top)
                for row in self.data['candidates']:
                    self.assertIn(row['url'], top)
                old_body = original.split('<article class="wrap research open-review">', 1)[1].split('</article>', 1)[0]
                expected = old_body.replace('<h1>', '<h2>').replace('</h1>', '</h2>').strip()
                self.assertTrue(expected in archive, 'Historical content must survive document whitespace normalization')
                parser = Tags()
                parser.feed(html)
                self.assertEqual(parser.h1, 1)
                self.assertFalse(parser.archive_open)
                self.assertEqual(len(parser.ids), len(set(parser.ids)))
                self.assertIn('../data/unfixed-open-issues-20261206.json' if language == 'zh-CN'
                              else 'href="data/unfixed-open-issues-20261206.json"', top)

    def test_issue_text_is_escaped(self):
        data = deepcopy(self.data)
        data['candidates'][0]['title'] = '<script>alert("x")</script>'
        html = queue.render(legacy.render(self.history, 'en'), data, 'en')
        self.assertNotIn('<script>alert(', html)
        self.assertIn('&lt;script&gt;', html)

    def test_normal_builder_keeps_strict_view_on_future_rebuilds(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'data').mkdir()
            (root / 'zh-cn').mkdir()
            (root / 'data/open-root-cause-review.json').write_text(json.dumps(self.history))
            (root / 'data/unfixed-open-issues-20261206.json').write_text(json.dumps(self.data))
            # Legacy validation resolves existing historical evidence against the real repository.
            with patch.object(legacy, 'ROOT', root), patch.object(legacy, 'validate'):
                legacy.main()
            for prefix in ('', 'zh-cn/'):
                html = (root / prefix / 'open-issues.html').read_text()
                self.assertEqual(html.count('<tr id="unfixed-'), len(self.data['candidates']))


if __name__ == '__main__':
    unittest.main()
