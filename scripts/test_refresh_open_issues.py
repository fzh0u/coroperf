"""Regression checks for PR acceptance metadata; no live API mutations."""
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import refresh_open_issues as refresh
import build_open_root_cause_review as review


class PullRequestStatusTests(unittest.TestCase):
    url = 'https://github.com/chriskohlhoff/asio/pull/1792'

    def payload(self, state='open', merged=False):
        return dict(number=1792, html_url=self.url, state=state, merged=merged,
                    merged_at='2026-12-02T00:00:00Z' if merged else None,
                    base={'repo': {'full_name': 'chriskohlhoff/asio'}},
                    head={'sha': 'a' * 40}, merge_commit_sha='b' * 40,
                    updated_at='2026-12-02T00:00:00Z', draft=False)

    def observe(self, payload):
        with patch.object(refresh, 'urlopen', return_value=io.StringIO(json.dumps(payload))):
            return refresh.check_pull_request(self.url)

    def test_merge_is_distinct_from_closure(self):
        for state, merged, expected in [('open', False, 'open'),
                                        ('closed', False, 'closed_unmerged'),
                                        ('closed', True, 'merged')]:
            with self.subTest(state=state, merged=merged):
                result = self.observe(self.payload(state, merged))
                self.assertEqual(expected, result['status'])
                self.assertIs(merged, result['merged'])

    def test_rejects_wrong_repository_and_inconsistent_merge(self):
        wrong_repo = self.payload()
        wrong_repo['base']['repo']['full_name'] = 'another/repository'
        for payload in [wrong_repo, self.payload('open', True)]:
            self.assertEqual('unconfirmed', self.observe(payload)['status'])

    def test_failed_check_preserves_last_success_and_diagnosis(self):
        previous = self.observe(self.payload())
        row = dict(upstream_pr_status=previous, root_cause_confirmed=True,
                   diagnosis_result={'en': 'Measured result'}, fix_screen='local_repair')
        with patch.object(refresh, 'urlopen', side_effect=TimeoutError('network timeout')):
            failed = refresh.check_pull_request(self.url)
        refresh.apply_pull_request_status(row, failed)
        self.assertIs(previous, row['upstream_pr_status'])
        self.assertEqual('network timeout', row['pr_status_check_error'])
        self.assertEqual('local_repair', row['fix_screen'])
        self.assertEqual({'en': 'Measured result'}, row['diagnosis_result'])
        self.assertTrue(row['root_cause_confirmed'])
        refresh.apply_pull_request_status(row, self.observe(self.payload('closed', True)))
        self.assertEqual('merged', row['upstream_pr_status']['status'])
        self.assertNotIn('pr_status_check_error', row)

    def test_pr_polling_still_runs_when_issue_polling_fails(self):
        row = dict(id='asio', upstream_pull_request=self.url)
        with patch.object(refresh, 'check_issue', return_value={'id': 'asio', 'status': 'unconfirmed'}), \
                patch.object(refresh, 'check_pull_request', return_value={'status': 'open'}) as poll:
            self.assertEqual('open', refresh.check(row)['pull_request']['status'])
            poll.assert_called_once_with(self.url)

    def test_bilingual_page_shows_merge_state_and_next_action(self):
        data = json.loads((Path(__file__).resolve().parents[1] /
                           'data/open-root-cause-review.json').read_text(encoding='utf-8'))
        row = next(row for row in data['candidates'] if row.get('upstream_pull_request') == self.url)
        row['upstream_pr_status'] = self.observe(self.payload('closed', True))
        for language, status, action in [('en', 'Merged upstream', 'Validate the merged revision'),
                                          ('zh-CN', '上游已合并', '检验上游合并版本')]:
            rendered = review.render(data, language)
            self.assertIn(status, rendered)
            self.assertIn(action, rendered)


class ArchivedInvestigationTests(unittest.TestCase):
    def test_published_diagnosis_keeps_its_anchor_and_evidence_after_closure(self):
        data = json.loads((review.ROOT / 'data/open-root-cause-review.json').read_text())
        row = dict(id='archive-example', reference='Example #1', url='https://example.com/1',
                   diagnosis_result={'en': 'Measured delay', 'zh-CN': '实测耗时'},
                   source_review_path='data/investigations/example.json')
        data['closed_investigations'][row['id']] = row
        for language, prefix in [('en', ''), ('zh-CN', '../')]:
            with self.subTest(language=language):
                page = review.render(data, language)
                self.assertEqual(1, page.count('id="archive-example"'))
                entry = page.split('id="archive-example"', 1)[1].split('</li>', 1)[0]
                self.assertIn(row['diagnosis_result'][language], entry)
                self.assertIn(f'href="{prefix}{row["source_review_path"]}"', entry)


class PendingSourceReviewTests(unittest.TestCase):
    def test_review_acknowledges_activity_across_tracker_timezones(self):
        row = dict(id='case', reference='Example #1', url='https://github.com/foo/bar/issues/1',
                   last_source_check='2026-12-02T09:00:00+08:00',
                   last_upstream_activity='2026-12-02T01:00:00Z',
                   upstream_pull_request='https://github.com/foo/bar/pull/2',
                   upstream_pr_status={'updated_at': '2026-12-02T01:01:00.400+0000'})
        data = dict(candidates=[row])
        [pending] = review.pending_upstream_reviews(data)
        self.assertEqual(['pull_request'], [update['kind'] for update in pending['updates']])
        self.assertEqual([pending], review.pending_upstream_reviews(data))
        row['last_source_check'] = '2026-12-02T01:02:00+00:00'
        self.assertEqual([], review.pending_upstream_reviews(data))

    def test_fallback_detects_state_change_without_advancing_it_on_a_later_poll(self):
        row = dict(id='case', reference='Example #1', url='https://github.com/foo/bar/issues/1',
                   last_source_check='2026-12-01T00:00:00Z', upstream_state='open',
                   last_upstream_activity='2026-11-30T00:00:00Z', root_cause_confirmed=False)
        first = dict(status='closed', checked_at='2026-12-02T00:00:00Z', method='Rendered state')
        refresh.apply_issue_status(row, first)
        refresh.apply_issue_status(row, dict(first, checked_at='2026-12-03T00:00:00Z'))
        refresh.apply_issue_status(row, dict(status='unconfirmed', api_error='timeout'))
        data = dict(candidates=[], closed_investigations={'case': row})
        [pending] = review.pending_upstream_reviews(data)
        self.assertEqual(first['checked_at'], pending['updates'][0]['activity_at'])
        self.assertFalse(row['root_cause_confirmed'])

    def test_daily_page_includes_changes_without_reopening_skipped_cases(self):
        data = json.loads((Path(__file__).resolve().parents[1] /
                           'data/open-root-cause-review.json').read_text(encoding='utf-8'))
        row = dict(id='example-1', reference='Example #1', url='https://example.com/issues/1',
                   stage='follow_up', language='Python', last_source_check='2026-12-02T00:00:00Z',
                   last_upstream_activity='2026-12-03T00:00:00Z')
        for field in ('question', 'first_step', 'known', 'patch', 'required_evidence',
                      'validation', 'limits', 'coroperf_addition'):
            row[field] = {'en': field, 'zh-CN': field}
        data.update(candidates=[row], closed_investigations={}, collection_snapshot={},
                    tracker_refresh=dict(checked_at='2026-12-03T01:00:00Z', success=1, attempted=1))
        labels = [('en', 'Upstream changes awaiting source review'), ('zh-CN', '待复核的上游更新')]
        for language, label in labels:
            self.assertIn(label, review.render(data, language))
        row['skip_reason'] = 'user_request'
        self.assertEqual([], review.pending_upstream_reviews(data))
        for language, label in labels:
            self.assertNotIn(label, review.render(data, language))


if __name__ == '__main__':
    unittest.main()
