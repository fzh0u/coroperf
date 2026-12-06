"""Render the source-reviewed, unfixed queue above the historical investigations."""
from html import escape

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


def render(legacy_html, data, language):
    validate(data)
    zh = language == 'zh-CN'
    tr = lambda en, cn: cn if zh else en
    e = escape
    prefix = '../' if zh else ''
    rows = []
    for row in data['candidates']:
        text = lambda field: e(row[field][language])
        queries = ''.join(
            f'<li><a href="{e(query["url"], quote=True)}">{e(query["query"])}</a>'
            f' · {query["open_count"]} open / {query["closed_count"]} closed</li>'
            for query in row['pr_queries']
        )
        rows.append(f'''<tr id="unfixed-{e(row['id'])}">
          <th scope="row"><a href="{e(row['url'], quote=True)}">{e(row['reference'])}</a>
            <small>{e(row['title'])}</small>
            <small>{tr('Reported', '报告日期')}: {e(row['issue_created_at'][:10])}</small></th>
          <td><p>{text('symptom')}</p><p><strong>{tr('Public input', '公开输入')}</strong>: {text('input')}</p></td>
          <td><p><strong>{tr('Open question', '待定位问题')}</strong>: {text('question')}</p>
            <p>{text('contribution')}</p></td>
          <td><span class="review-status">{tr('Open · no matching repair or PR found', 'Open · 未发现对应修复或 PR')}</span>
            <p>{text('environment')}</p><p>{text('admission_gap')}</p>
            <details><summary>{tr('Review evidence', '核对依据')}</summary>
              <p>{text('pr_review')}</p><p>{tr('Full discussion checked', '完整讨论核对于')}: {e(row['source_checked_at'])}</p>
              <p>{row['comments_checked']} {tr('comments', '条评论')} / {row['timeline_nodes_checked']} {tr('timeline nodes', '个时间线节点')}</p>
              <ul>{queries}</ul>
            </details></td></tr>''')
    marker = '<article class="wrap research open-review">'
    assert legacy_html.count(marker) == 1
    archive = legacy_html.split(marker, 1)[1].split('</article>', 1)[0]
    archive = archive.replace('<h1>', '<h2>').replace('</h1>', '</h2>')
    title = tr('Open Issues: unfixed root-cause candidates', 'Open Issues：未修复的根因排查候选')
    description = tr(
        'Open async performance bugs with public inputs and a documented CoroPerf investigation route; no matching repair or associated PR found in the reviewed sources.',
        '仍未解决的异步性能问题：有公开输入及 CoroPerf 调查路线，已读来源中未发现对应修复或关联 PR。')
    body = f'''<article class="wrap research open-review">
      <h1>{title}</h1><p>{description}</p>
      <p class="review-meta">{tr('Source review snapshot', '来源核对快照')}: {e(data['checked_at'])}
        · {len(rows)} {tr('candidates', '个候选')}
        · <a href="{prefix}data/unfixed-open-issues-20261206.json">{tr('Evidence and selection records', '证据与收录记录')}</a></p>
      <p>{tr('These are investigation candidates. No candidate or CoroPerf workload was run for this collection. Exact target admission and any extra event mapping are listed per issue.', '这些条目用于下一步根因排查。本次收集未运行候选程序或 CoroPerf；精确目标的采集准入与额外事件关联要求逐项列出。')}</p>
      <p class="review-meta">{tr('No matching PR found means the full issue discussion, timeline, issue-number search and listed topic searches were checked at the recorded time. Unlinked changes may remain undiscovered. An existing workaround does not establish a repair of the original failure.', '“未发现对应 PR”指在所记时间检查了完整讨论、时间线、编号检索及列出的主题检索；仍可能存在未关联的改动。已有绕过办法不等于原始故障已修复。')}</p>
      <div class="review-scroll" id="unfixed-issues"><table>
        <thead><tr><th>Issue</th><th>{tr('Failure and input', '现象与输入')}</th><th>{tr('CoroPerf investigation', 'CoroPerf 排查方向')}</th><th>{tr('Status and remaining requirements', '状态与待补条件')}</th></tr></thead>
        <tbody>{''.join(rows)}</tbody></table></div>
      <details class="diagnosis-protocol" id="historical-investigations">
        <summary>{tr('Historical investigations and earlier screening (outside this queue)', '历史调查与早期筛查（不计入本清单）')}</summary>
        <p>{tr('Earlier diagnoses, patches, verification results and input gaps retain their original evidence and dates below.', '下方保留早期诊断、补丁、验证结果及输入缺口的原始证据和日期。')}</p>{archive}
      </details></article>'''
    return document('open-issues.html', title, description, body, language).replace(
        '</head>', f'<link rel="stylesheet" href="{prefix}assets/open-issues.css">\n</head>')
