"""Publication checks for the chronological issue list; no candidate programs run."""
from copy import deepcopy
from datetime import datetime
from html import escape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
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

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        self.h1 += tag == 'h1'
        if 'id' in values:
            self.ids.append(values['id'])


class StrictQueueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((ROOT / 'data/unfixed-open-issues-20261206.json').read_text())
        cls.history = json.loads((ROOT / 'data/open-root-cause-review.json').read_text())

    def with_pending_candidate(self):
        # The published queue may be empty after the last candidate has been tested.
        row = dict(id='example--pending--1', reference='example/pending #1',
                   url='https://github.com/example/pending/issues/1', title='Pending case',
                   mechanism='Python asyncio', state='open', issue_created_at='2026-12-01T12:00:00Z',
                   source_checked_at=self.data['checked_at'], complete_thread_review=True,
                   public_input_available=True, backend_route_documented=True, root_cause_confirmed=False,
                   repair_found=False, public_repair_validated=False, local_reproduction_run=False,
                   local_coroperf_verification_run=False, associated_pull_requests=[], repair_pull_requests=[],
                   comments_checked=0, timeline_nodes_checked=0)
        row['pr_queries'] = [dict(query=q, url=row['url'], open_count=0, closed_count=0)
                             for q in ('is:pr 1', 'is:pr pending')]
        for field in ('symptom', 'input', 'question', 'contribution', 'environment', 'admission_gap', 'pr_review'):
            row[field] = {'en': field, 'zh-CN': field}
        return dict(self.data, candidates=[row])

    def test_ineligible_or_unreviewed_case_stops_publication(self):
        changes = [dict(state='closed'), dict(associated_pull_requests=['/pull/1']),
                   dict(repair_pull_requests=['/pull/2']), dict(root_cause_confirmed=True),
                   dict(repair_found=True), dict(public_repair_validated=True),
                   dict(local_coroperf_verification_run=True), dict(complete_thread_review=False),
                   dict(public_input_available=False), dict(backend_route_documented=False)]
        for change in changes:
            with self.subTest(change=change):
                data = self.with_pending_candidate()
                data['candidates'][0].update(change)
                with self.assertRaises(AssertionError):
                    queue.render(legacy.render(self.history, 'en'), data, 'en', self.history)

    def test_all_new_and_old_records_are_visible_together_in_time_order(self):
        old_rows = [*self.history['candidates'], *self.history.get('closed_investigations', {}).values()]
        collected = [row for group in self.history.get('collection_snapshot', {}).get('groups', {}).values() for row in group]
        expected_ids = {r['id'] for r in [*old_rows, *collected, *self.data['candidates']]}
        for language in ('en', 'zh-CN'):
            with self.subTest(language=language):
                original = legacy.render(self.history, language)
                html = queue.render(original, self.data, language, self.history)
                table = html.split('<div class="review-scroll" id="issues"><table>', 1)[1].split('</table>', 1)[0]
                row_html = re.findall(r'<tr id="[^"]+">.*?</tr>', table, re.S)
                self.assertEqual(len(row_html), len(expected_ids))
                stamps = []
                for rendered in row_html:
                    first_cell = rendered.split('</th>', 1)[0]
                    stamp = re.search(r'<time datetime="([^"]+)">', first_cell).group(1)
                    stamps.append(datetime.fromisoformat(stamp.replace('Z', '+00:00')))
                self.assertEqual(stamps, sorted(stamps, reverse=True))
                for row in [*old_rows, *self.data['candidates']]:
                    self.assertTrue(escape(row['reference']) in table, row['id'])
                for row in old_rows:
                    self.assertTrue(escape(row['known'][language]) in table, row['id'])
                    if result := row.get('diagnosis_result'):
                        self.assertTrue(escape(result[language]) in table, row['id'])
                self.assertNotIn('<details class="diagnosis-protocol" id="historical-investigations">', html)
                self.assertEqual(html.count('<div class="review-scroll"'), 1)
                parser = Tags()
                parser.feed(html)
                self.assertEqual(parser.h1, 1)
                self.assertEqual(len(parser.ids), len(set(parser.ids)))

    def test_chronology_compares_actual_time_across_offsets(self):
        rows = [dict(id='earlier', timestamp='2026-12-06T10:00:00+08:00'),
                dict(id='later', timestamp='2026-12-06T03:00:00Z')]
        self.assertEqual([r['id'] for r in queue.chronological(rows)], ['later', 'earlier'])

    def test_later_investigation_keeps_its_evidence_without_duplicate_entry(self):
        history = deepcopy(self.history)
        row = deepcopy(history['candidates'][0])
        data = self.with_pending_candidate()
        row.update(id=data['candidates'][0]['id'], reference='Subsequent investigation', stage='diagnosed')
        row.pop('prior_candidate_anchor', None)
        history['candidates'].append(row)
        html = queue.render(legacy.render(history, 'en'), data, 'en', history)
        self.assertIn('Subsequent investigation', html)
        self.assertNotIn('id="unfixed-' + row['id'] + '"', html)

    def test_locally_tested_candidates_link_to_current_evidence(self):
        for language, prefix in [('en', ''), ('zh-CN', '../')]:
            html = queue.render(legacy.render(self.history, language), self.data, language, self.history)
            for tested in self.data.get('local_tests', []):
                row = re.search(r'<tr id="' + re.escape(tested['id']) + r'">.*?</tr>', html, re.S).group()
                self.assertIn('id="unfixed-' + tested['id'] + '"', row)
                self.assertIn(escape(tested['local_controls'][language]), row)
                if tested.get('original_failure_reproduced_locally') is False:
                    self.assertIn('原始故障待定位' if prefix else 'original failure still open', row)
                    self.assertFalse(tested['root_cause_confirmed'])
                for key in ('evidence_path', 'artifacts_path'):
                    self.assertIn(f'href="{prefix}{tested[key]}"', row)
                    self.assertTrue((ROOT / tested[key]).is_file())

    def test_issue_text_is_escaped(self):
        data = self.with_pending_candidate()
        data['candidates'][0]['title'] = '<script>alert("x")</script>'
        html = queue.render(legacy.render(self.history, 'en'), data, 'en', self.history)
        self.assertNotIn('<script>alert(', html)
        self.assertIn('&lt;script&gt;', html)

    def test_normal_builder_keeps_combined_view_on_future_rebuilds(self):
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
                self.assertIn('dask/distributed #8644', html)
                self.assertIn('<div class="review-scroll" id="issues">', html)


if __name__ == '__main__':
    unittest.main()
