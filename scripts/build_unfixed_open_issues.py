"""Merge new and earlier issue records into one chronological list."""
from datetime import datetime, timezone
from html import escape
import re

from build import document


def eligible(row):
    return (
        row.get('state') == 'open'
        and row.get('complete_thread_review') is True
        and row.get('public_input_available') is True
        and row.get('backend_route_documented') is True
        and row.get('root_cause_confirmed') is False
        and row.get('repair_found') is False
        and row.get('public_repair_validated') is False
        and row.get('local_reproduction_run') is False
        and row.get('local_coroperf_verification_run') is False
        and row.get('associated_pull_requests') == []
        and row.get('repair_pull_requests') == []
    )


def validate(data):
    assert data['schema'] == 1
    assert data['checked_at']
    ids = [row['id'] for row in data['candidates']]
    assert len(ids) == len(set(ids))
    for row in data['candidates']:
        assert eligible(row), row['id']
        assert row['url'].startswith('https://github.com/')
        assert row['source_checked_at'] and row['issue_created_at']
        assert len(row['pr_queries']) >= 2
        for field in ('symptom', 'input', 'question', 'contribution', 'environment', 'admission_gap', 'pr_review'):
            assert all(row[field].get(lang) for lang in ('en', 'zh-CN')), (row['id'], field)


def record_time(row, fallback):
    for field in ('source_checked_at', 'last_source_check', 'collected_at'):
        if row.get(field):
            return row[field], 'source' if field != 'collected_at' else 'collection'
    return fallback, 'snapshot'


def chronological(records):
    def key(record):
        stamp = datetime.fromisoformat(record['timestamp'].replace('Z', '+00:00'))
        return stamp.astimezone(timezone.utc), record['id']
    return sorted(records, key=key, reverse=True)


def render(legacy_html, data, language, history):
    from build_open_root_cause_review import render_rows

    validate(data)
    zh = language == 'zh-CN'
    tr = lambda en, cn: cn if zh else en
    e = escape
    prefix = '../' if zh else ''
    records = {}
    old_rows = [*history['candidates'], *history.get('closed_investigations', {}).values()]
    closed = set(history.get('closed_investigations', {}))
    for row, html in zip(old_rows, render_rows(old_rows, language)):
        timestamp, kind = record_time(row, history['reviewed_at'])
        if row['id'] in closed:
            html = re.sub(r'<span class="review-status">.*?</span>',
                          '<span class="review-status">' + tr('Closed upstream', '上游已关闭') + '</span>', html, count=1)
            if summary := row.get('closure_summary', {}).get(language):
                html = html.replace('</dl>', f'<dt>{tr("Closure summary", "关闭记录")}</dt><dd>{e(summary)}</dd></dl>', 1)
        records[row['id']] = dict(id=row['id'], timestamp=timestamp, time_kind=kind, html=html)

    for row in data['candidates']:
        if row['id'] in records:
            # Subsequent investigations retain their diagnosis, patch and verification history.
            continue
        text = lambda field: e(row[field][language])
        queries = ''.join(
            f'<li><a href="{e(query["url"], quote=True)}">{e(query["query"])}</a>'
            f' · {query["open_count"]} open / {query["closed_count"]} closed</li>'
            for query in row['pr_queries']
        )
        html = f'''<tr id="unfixed-{e(row['id'])}">
          <th scope="row"><a href="{e(row['url'], quote=True)}">{e(row['reference'])}</a>
            <small>{e(row['title'])}</small>
            <small>{tr('Reported', '报告日期')}: {e(row['issue_created_at'][:10])}</small></th>
          <td>{e(row['mechanism'])}</td>
          <td><p>{text('symptom')}</p><p><strong>{tr('Public input', '公开输入')}</strong>: {text('input')}</p>
            <p><strong>{tr('Open question', '待定位问题')}</strong>: {text('question')}</p>
            <p>{text('contribution')}</p></td>
          <td><span class="review-status">{tr('Open · no matching repair or PR found', 'Open · 未发现对应修复或 PR')}</span>
            <p>{text('environment')}</p><p>{text('admission_gap')}</p>
            <details><summary>{tr('Review evidence', '核对依据')}</summary>
              <p>{text('pr_review')}</p><p>{tr('Full discussion checked', '完整讨论核对于')}: {e(row['source_checked_at'])}</p>
              <p>{row['comments_checked']} {tr('comments', '条评论')} / {row['timeline_nodes_checked']} {tr('timeline nodes', '个时间线节点')}</p>
              <ul>{queries}</ul>
            </details></td></tr>'''
        records[row['id']] = dict(id=row['id'], timestamp=row['source_checked_at'], time_kind='source', html=html)

    batch = history.get('collection_snapshot', {})
    for group in batch.get('groups', {}).values():
        for row in group:
            if row['id'] in records:
                continue
            note = batch.get('pending_evidence', {}).get(row['id'], {})
            links = []
            for path, label in [(note.get('metrics_path'), tr('Reported metrics and sources', '上游指标与来源')),
                                (batch.get('pending_source_stacks', {}).get(row['id']), tr('Reported stack analysis', '上游栈分析'))]:
                if path:
                    links.append(f'<a href="{e(prefix + path)}">{label}</a>')
            html = (f'<tr id="collected-{e(row["id"])}"><th scope="row"><a href="{e(row["url"])}">'
                    f'{e(row["repository"])} #{row["number"]}</a></th><td>—</td>'
                    f'<td><p>{e(row["title"])}</p><p>{e(note.get(language, ""))}</p>{" · ".join(links)}</td>'
                    f'<td><span class="review-status">{tr("Collected · not tested in that batch", "早期收录 · 该批尚未实测")}</span></td></tr>')
            records[row['id']] = dict(id=row['id'], timestamp=batch['checked_at'], time_kind='collection', html=html)

    ordered = chronological(records.values())
    rows = []
    for record in ordered:
        label = {'source': tr('Source checked', '来源核对'), 'collection': tr('Collected', '收录时间'),
                 'snapshot': tr('Initial review snapshot', '初次审阅快照')}[record['time_kind']]
        stamp = e(record['timestamp'])
        utc = datetime.fromisoformat(record['timestamp'].replace('Z', '+00:00')).astimezone(timezone.utc)
        date = f'<small>{label}: <time datetime="{stamp}">{utc:%Y-%m-%d %H:%M} UTC</time></small>'
        rows.append(record['html'].replace('</th>', date + '</th>', 1))

    marker = '<article class="wrap research open-review">'
    assert legacy_html.count(marker) == 1
    earlier = legacy_html.split(marker, 1)[1].split('</article>', 1)[0]
    earlier = re.sub(r'<div class="review-scroll" id="issues"><table>.*?</table></div>', '', earlier, count=1, flags=re.S)
    earlier = re.sub(r'<section class="diagnosis-protocol" id="closed-investigations">.*?</section>', '', earlier, count=1, flags=re.S)
    earlier = earlier.replace('<h1>Open Issues</h1>', '<h2>' + tr('Earlier review notes', '早期审阅记录') + '</h2>')
    title = tr('Open Issues', 'Open Issues：收集与调查记录')
    description = tr(
        'New and earlier issues in one list, newest records first. Each entry retains its investigation, repair and verification status.',
        '新旧 Issue 合并展示，按记录时间从新到旧排列；逐项保留调查、修复及验证状态。')
    body = f'''<article class="wrap research open-review">
      <h1>{title}</h1><p>{description}</p>
      <p class="review-meta">{tr('New-candidate review snapshot', '新增候选核对快照')}: {e(data['checked_at'])}
        · {len(rows)} {tr('issue records', '条 Issue 记录')}
        · <a href="{prefix}data/unfixed-open-issues-20261206.json">{tr('Evidence and selection records', '证据与收录记录')}</a></p>
      <p class="review-meta">{tr('Sorted by the recorded source-review or collection time, rather than the age of the GitHub issue. Entries without an individual timestamp use the initial review snapshot, labeled accordingly.', '按已记录的来源核对或收录时间排序，不按 GitHub Issue 的创建日期；缺少逐条时间的记录使用初次审阅快照，并注明日期含义。')}</p>
      <p>{tr('The three additions from 2026-12-06 have not been run locally; no matching repair or associated PR was found in their reviewed sources. Earlier diagnoses, verified results, PRs and closed issues remain visible with their original evidence.', '2026-12-06 新增的三项尚未在本地运行，已读来源中未发现对应修复或关联 PR；旧条目的诊断、验证结果、PR 及关闭状态均保留展示。')}</p>
      <span id="unfixed-issues"></span><span id="closed-investigations"></span>
      <div class="review-scroll" id="issues"><table>
        <thead><tr><th>{tr('Issue / record time', 'Issue／记录时间')}</th><th>{tr('Language / execution', '语言／执行机制')}</th><th>{tr('Question, CoroPerf contribution and evidence', '问题、CoroPerf 价值与证据')}</th><th>{tr('Status and remaining requirements', '状态与待补条件')}</th></tr></thead>
        <tbody>{''.join(rows)}</tbody></table></div>
      <section class="diagnosis-protocol" id="historical-investigations">{earlier}</section></article>'''
    return document('open-issues.html', title, description, body, language).replace(
        '</head>', f'<link rel="stylesheet" href="{prefix}assets/open-issues.css">\n</head>')
