#!/usr/bin/env python3
"""Render the bilingual, source-reviewed queue without altering verified cases."""
from datetime import datetime
from html import escape as e
import json
from pathlib import Path
import re

from build import document

ROOT = Path(__file__).resolve().parents[1]


def tracker_time(value):
    if not isinstance(value, str):
        return None
    # GitHub uses Z, while several Jira snapshots use a compact numeric offset.
    value = re.sub(r'([+-][0-9]{2})([0-9]{2})$', r'\1:\2', value.replace('Z', '+00:00'))
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else None


def pending_upstream_reviews(data):
    """List public tracker activity newer than each entry's full source review."""
    pending = []
    rows = [*data['candidates'], *data.get('closed_investigations', {}).values()]
    for row in rows:
        last_review = tracker_time(row.get('last_source_check'))
        if not last_review or row.get('skip_reason') == 'user_request':
            continue
        issue_updates = [row.get('last_upstream_activity'), row.get('last_upstream_state_change_detected')]
        pull_request = row.get('upstream_pr_status', {})
        updates = []
        for kind, url, times in (
            ('issue', row['url'], issue_updates),
            ('pull_request', row.get('upstream_pull_request'), [pull_request.get('updated_at')]),
        ):
            valid = [(stamp, parsed) for stamp in times if (parsed := tracker_time(stamp)) is not None]
            if url and valid and (newest := max(valid, key=lambda item: item[1]))[1] > last_review:
                updates.append(dict(kind=kind, url=url, activity_at=newest[0]))
        if updates:
            pending.append(dict(id=row['id'], reference=row['reference'], updates=updates))
    return pending


def validate(data):
    """Curation is explicit; an open/skipped review alone never qualifies."""
    ids = [row['id'] for row in data['candidates']]
    assert len(ids) == len(set(ids)), 'Duplicate investigation candidate'
    assert not set(ids) & {row['id'] for row in data['not_primary']}
    batch = data.get('collection_snapshot', {})
    collected = {item['id'] for group in batch.get('groups', {}).values() for item in group}
    for key, note in batch.get('pending_evidence', {}).items():
        assert key in collected and all(note.get(lang) for lang in ('en', 'zh-CN')), key
        if path := note.get('metrics_path'):
            assert (ROOT / path).is_file(), (key, path)
    for key, path in batch.get('pending_source_stacks', {}).items():
        assert key in collected and (ROOT / path).is_file(), (key, path)
    for row in data['candidates']:
        assert row['stage'] in {'candidate', 'follow_up', 'status_check', 'diagnosed'}
        for field in ('question', 'known', 'patch', 'coroperf_addition',
                      'required_evidence', 'diagnosis_plan', 'validation', 'limits', 'first_step'):
            assert all(row[field].get(lang) for lang in ('en', 'zh-CN')), (row['id'], field)
        for field in ('reproducer', 'reproduction_result'):
            if field in row:
                assert all(row[field].get(lang) for lang in ('en', 'zh-CN')), (row['id'], field)


def render_collection(data, language):
    batch = data.get('collection_snapshot')
    if not batch:
        return ''
    zh = language == 'zh-CN'
    opened = {r['id']: r for r in data['candidates']}
    reviewed = {**data.get('closed_investigations', {}), **opened}
    measured = batch['investigated']
    confirmed = sum(reviewed[key]['root_cause_confirmed'] for key in measured)
    groups = batch['groups']
    total = sum(len(items) for items in groups.values())
    count = len(measured)
    title = '本批收集的 Issue' if zh else 'Collected issues in this batch'
    status = (f'{len(groups["candidates"])} 个主候选，{len(groups["reserves"])} 个备选。'
              f'已实测 {count} 个，其中 {confirmed} 个取得本地根因证据，{count-confirmed} 个仍待确认。' if zh else
              f'{len(groups["candidates"])} primary candidates and {len(groups["reserves"])} reserves. '
              f'{count} tested locally, {confirmed} with verified causes and {count-confirmed} still under investigation.')
    results = []
    for key in measured:
        row = reviewed[key]
        href = '#' + key if key in opened else row['url']
        results.append(f'<li><a href="{e(href)}">{e(row["reference"])}</a> · '
                       f'{e(row["diagnosis_result"][language])}</li>')
    pending = []
    for group, items in groups.items():
        label = (('主候选' if zh else 'Candidate') if group == 'candidates'
                 else ('备选' if zh else 'Reserve'))
        for row in items:
            if row['id'] in measured:
                continue
            ref = f'{row["repository"]} #{row["number"]}'
            review = batch.get('pending_evidence', {}).get(row['id'], {})
            note = review.get(language)
            evidence = f'<br><small>{e(note)}</small>' if note else ''
            if path := review.get('metrics_path'):
                href = ('../' if zh else '') + path
                caption = '上游性能指标与来源' if zh else 'Reported performance metrics and sources'
                evidence += f' <a href="{e(href)}">{caption}</a>'
            stack = batch.get('pending_source_stacks', {}).get(row['id'])
            if stack:
                href = ('../' if zh else '') + stack
                caption = 'CoroPerf 上游栈分析' if zh else 'CoroPerf analysis of the reported stack'
                evidence += f' <a href="{e(href)}">{caption}</a>'
            pending.append(f'<li id="pending-{e(row["id"])}">{label} · <a href="{e(row["url"])}">{e(ref)}</a> · '
                           f'{e(row["title"])}{evidence}</li>')
    pending_title = f'本批未实测的 {total-count} 个 Issue' if zh else f'{total-count} issues not tested in this batch'
    stamp = e(batch['checked_at'])
    date_label = '收集时间' if zh else 'Collected'
    return (f'<section id="collected-issues" class="diagnosis-protocol"><h2>{title}</h2>'
            f'<p>{status} {date_label} <time datetime="{stamp}">{stamp[:10]} UTC {stamp[11:16]}</time></p>'
            f'<ul>{"".join(results)}</ul><details><summary>{pending_title}</summary>'
            f'<ul>{"".join(pending)}</ul></details></section>')


def render_rows(candidates, language):
    zh = language == 'zh-CN'
    def tr(en, cn):
        return cn if zh else en
    rows = []
    for row in candidates:
        next_step = row['first_step'][language]
        if row.get('upstream_pull_request'):
            pr_state = row.get('upstream_pr_status', {}).get('status')
            next_step = {
                'merged': tr('Validate the merged revision on the recorded reproducer.',
                             '用已记录的复现程序检验上游合并版本。'),
                'closed_unmerged': tr('Review upstream feedback on the unmerged PR.',
                                      '核对未合并 PR 的上游反馈。'),
                'open': tr('Follow upstream PR review and CI.', '跟进上游 PR 评审与 CI。'),
            }.get(pr_state, next_step)
        target = row.get('investigation_path', row['url'])
        source = (f'<small><a href="{e(row["url"])}">{tr("Upstream issue", "上游 issue")}</a></small>'
                  if row.get('investigation_path') else '')
        status = (tr('Skipped at user request', '按用户要求跳过') if row.get('skip_reason') == 'user_request' else
                  tr('Cause verified locally', '本地根因已验证') if row['stage'] == 'diagnosed' else
                  tr('Bottleneck identified upstream', '上游已定位主要耗时') if row.get('upstream_cause_identified') else
                  tr('Failing input / environment needed', '需要失败输入／对应环境') if row.get('input_gap') else
                  tr('Status check pending', '先核验状态') if row['stage'] == 'status_check' else
                  tr('Reproduced locally', '已在本地复现') if row.get('reproduction_result') else
                  tr('Tested locally · original failure still open', '已做本地对照 · 原始故障待定位') if row.get('local_comparison_only') else
                  tr('Diagnosis pending', '待定位验证'))
        fields = [('known', 'Existing evidence', '已有证据'),
                  ('patch', 'Root-cause / repair screen', '根因／修复筛查'),
                  ('required_evidence', 'Observations to collect', '需要采集的证据'),
                  ('validation', 'Validation against the original failure', '如何验证原始失败'),
                  ('limits', 'Environment and coverage gaps', '环境与覆盖缺口')]
        details = ''.join(f'<dt>{tr(en, cn)}</dt><dd>{e(row[key][language])}</dd>' for key, en, cn in fields)
        reproduction = ''
        if 'reproducer' in row:
            reproduction += (f'<dt>{tr("Upstream reproduction", "上游复现步骤")}</dt>'
                             f'<dd>{e(row["reproducer"][language])} '
                             f'<a href="{e(row["url"])}">{tr("Original program", "原始程序")}</a></dd>')
        if 'reproduction_result' in row:
            reproduction += (f'<dt>{tr("Local reproduction result", "本地复现结果")}</dt>'
                             f'<dd>{e(row["reproduction_result"][language])}</dd>')
        details = reproduction + details
        checked = row.get('last_source_check')
        if checked:
            details += (f'<dt>{tr("Source checked", "来源检查时间")}</dt>'
                        f'<dd><time datetime="{e(checked)}">{e(checked)}</time></dd>')
        status_check = row.get('last_status_check')
        if status_check:
            details += (f'<dt>{tr("Latest tracker-status check", "最近 tracker 状态检查")}</dt>'
                        f'<dd><time datetime="{e(status_check)}">{e(status_check)}</time> · '
                        f'{e(row.get("upstream_state", "unconfirmed"))}</dd>')
        plan = row.get('diagnosis_plan')
        if plan:
            details += f'<dt>{tr("Competing explanations", "需要区分的解释")}</dt><dd>{e(plan[language])}</dd>'
        evidence = row.get('diagnosis_result')
        if row.get('preparation_result'):
            details += f'<dt>{tr("Preparation and collector checks", "准备与采集检查")}</dt><dd>{e(row["preparation_result"][language])}</dd>'
        if row.get('offline_review_result'):
            details += f'<dt>{tr("Reporter profile analysis", "报告者轨迹分析")}</dt><dd>{e(row["offline_review_result"][language])}</dd>'
        if row.get('source_review_result'):
            details += f'<dt>{tr("Source review", "来源复核")}</dt><dd>{e(row["source_review_result"][language])}</dd>'
        if follow_up := row.get('upstream_follow_up_url'):
            details += (f'<dt>{tr("Upstream follow-up", "上游跟帖")}</dt>'
                        f'<dd><a href="{e(follow_up)}">{tr("Public cross-check", "公开对照")}</a></dd>')
        if row.get('input_gap'):
            details += f'<dt>{tr("Input needed to continue diagnosis", "继续定位所需输入")}</dt><dd>{e(row["input_gap"][language])}</dd>'
        if row.get('source_review_path'):
            review_link = ('../' if zh else '') + row['source_review_path']
            details += f'<dt>{tr("Review data", "复核数据")}</dt><dd><a href="{e(review_link)}">{tr("Evidence and source hashes", "证据与来源哈希")}</a></dd>'
        if artifact := row.get('test_artifacts_path'):
            href = ('../' if zh else '') + artifact
            details += f'<dt>{tr("Local test artifacts", "本地实测记录")}</dt><dd><a href="{e(href)}">{tr("Download traces and controls", "下载追踪与对照数据")}</a></dd>'
        if row.get('repair_patch_path'):
            patch_link = ('../' if zh else '') + row['repair_patch_path']
            details += f'<dt>{tr("Local patch", "本地补丁")}</dt><dd><a href="{e(patch_link)}">{tr("Download patch and regression", "下载补丁与回归测试")}</a></dd>'
        if row.get('upstream_pull_request'):
            pr_link = row['upstream_pull_request']
            details += f'<dt>{tr("Upstream pull request", "上游 PR")}</dt><dd><a href="{e(pr_link)}">{e(pr_link.rsplit("/", 1)[-1])}</a></dd>'
            pr = row.get('upstream_pr_status', {})
            pr_label = {
                'open': tr('Open; not merged', '开放，尚未合并'),
                'closed_unmerged': tr('Closed without merging', '已关闭，未合并'),
                'merged': tr('Merged upstream', '上游已合并'),
            }.get(pr.get('status'), tr('Status unconfirmed', '状态未核实'))
            if pr.get('checked_at'):
                pr_label += ' · ' + pr['checked_at']
            if row.get('pr_status_check_error'):
                pr_label += (tr(' · Latest check failed; last successful observation shown',
                                ' · 最近一次检查失败；此处为上次成功观测') if pr.get('checked_at')
                             else tr(' · Latest check failed', ' · 最近一次检查失败'))
            details += f'<dt>{tr("PR acceptance status", "PR 接收状态")}</dt><dd>{e(pr_label)}</dd>'
        if row.get('pr_preparation_path'):
            preparation_link = ('../' if zh else '') + row['pr_preparation_path']
            details += f'<dt>{tr("Prepared PR", "已准备的 PR 材料")}</dt><dd><a href="{e(preparation_link)}">{tr("Problem, patch and validation", "问题、补丁与验证结果")}</a></dd>'
        if evidence:
            details += f'<dt>{tr("Measured diagnosis result", "定位实测结果")}</dt><dd>{e(evidence[language])}</dd>'
        else:
            details += f'<dt>{tr("Measured diagnosis result", "定位实测结果")}</dt><dd>{tr("Not measured: diagnosis time, speedup and a validated cause remain unavailable.", "尚未测量：定位耗时、提速和已验证根因均无结果。")}</dd>'
        contribution = tr('Observed CoroPerf contribution', 'CoroPerf 已补充的定位证据') if row['stage'] == 'diagnosed' or row.get('new_execution') else tr('Proposed CoroPerf contribution', 'CoroPerf 拟补充的定位证据')
        alias = f'<span id="{e(row["prior_candidate_anchor"])}"></span>' if row.get('prior_candidate_anchor') else ''
        rows.append(f'<tr id="{e(row["id"])}"><th scope="row">{alias}<a href="{e(target)}">{e(row["reference"])}</a>{source}</th>'
                    f'<td>{e(row["language"])}</td><td><p>{e(row["question"][language])}</p>'
                    f'<p><strong>{contribution}</strong><br>{e(row["coroperf_addition"][language])}</p>'
                    f'<details><summary>{tr("Evidence and validation plan", "展开证据与验证计划")}</summary><dl>{details}</dl></details></td>'
                    f'<td><span class="review-status">{status}</span><p>{e(next_step)}</p></td></tr>')
    return rows


def render(data, language):
    zh = language == 'zh-CN'
    def tr(en, cn):
        return cn if zh else en
    rows = render_rows(data['candidates'], language)
    title = 'Open Issues'
    skipped = sum(row.get('skip_reason') == 'user_request' for row in data['candidates'])
    pending = sum(row['stage'] == 'status_check' and not row.get('skip_reason') and not row.get('input_gap') for row in data['candidates'])
    input_gaps = sum(bool(row.get('input_gap')) and not row.get('skip_reason') and row['stage'] != 'diagnosed' for row in data['candidates'])
    diagnosed = sum(row['stage'] == 'diagnosed' for row in data['candidates'])
    description = tr(f'{diagnosed} locally verified causes; {len(rows) - pending - diagnosed - skipped - input_gaps} diagnosis candidates; {input_gaps} need failing inputs/environments; {pending} awaiting status checks; {skipped} skipped at user request.', f'{diagnosed} 个本地已验证根因，{len(rows) - pending - diagnosed - skipped - input_gaps} 个可继续定位候选，{input_gaps} 个需要失败输入／对应环境，{pending} 个先核验状态，{skipped} 个按用户要求跳过。')
    prefix = '../' if zh else ''
    archived_results = []
    for row in data.get('closed_investigations', {}).values():
        result = row.get('diagnosis_result')
        if not result or row.get('skip_reason'):
            continue
        links = []
        if path := row.get('source_review_path'):
            links.append(f'<a href="{e(prefix + path)}">{tr("Evidence", "证据")}</a>')
        if pr := row.get('upstream_pull_request'):
            links.append(f'<a href="{e(pr)}">{tr("Upstream PR", "上游 PR")}</a>')
        summary = row.get('closure_summary', {}).get(language)
        archived_results.append(
            f'<li id="{e(row["id"])}"><a href="{e(row["url"])}">{e(row["reference"])}</a>'
            f'<p>{e(result[language])}</p>'
            + (f'<p>{e(summary)}</p>' if summary else '')
            + ' · '.join(links) + '</li>')
    archive_html = ''
    if archived_results:
        archive_html = (f'<section class="diagnosis-protocol" id="closed-investigations">'
                        f'<h2>{tr("Closed upstream", "上游已关闭的案例")}</h2>'
                        f'<ul>{"".join(archived_results)}</ul></section>')
    refresh_html = ''
    if refresh := data.get('tracker_refresh'):
        pending_reviews = pending_upstream_reviews(data)
        checked = refresh['checked_at']
        counts = tr(f"{refresh['success']}/{refresh['attempted']} tracker states checked",
                    f"已核对 {refresh['success']}/{refresh['attempted']} 条上游状态")
        pending_count = tr(f"{len(pending_reviews)} cases updated since source review",
                           f"{len(pending_reviews)} 个案例在来源复核后有更新")
        refresh_html = (
            f'<p class="review-meta">{tr("Latest tracker refresh", "最近上游巡检")} '
            f'<time datetime="{e(checked)}">{e(checked)}</time> · {e(counts)} · {e(pending_count)} · '
            f'<a href="{prefix}data/open-issues-refresh.json">{tr("Refresh data", "巡检数据")}</a></p>'
        )
        if pending_reviews:
            items = []
            for row in pending_reviews:
                links = []
                for update in row['updates']:
                    label = tr('Issue', 'Issue') if update['kind'] == 'issue' else tr('Pull request', 'PR')
                    links.append(f'<a href="{e(update["url"])}">{label}</a> {e(update["activity_at"])}')
                items.append(f'<li>{e(row["reference"])} · {" · ".join(links)}</li>')
            refresh_html += (
                f'<details><summary>{tr("Upstream changes awaiting source review", "待复核的上游更新")}</summary>'
                f'<ul>{"".join(items)}</ul></details>'
            )
    screening = data.get('latest_screening')
    screening_html = ''
    if screening:
        screened = screening['reports_checked']
        repairs = screening['repair_or_solution_reported']
        screening_html = (f'<p class="review-meta"><a href="{e(prefix + screening["path"])}">'
                          f'{tr("Latest additional source screening", "最近增量来源筛查")}</a>：'
                          f'{tr(f"{screened} vLLM reports checked; {repairs} already have repair/solution leads. No new verified cause.", f"核对 {screened} 条 vLLM 报告，其中 {repairs} 条已有修复／解决线索；未新增已验证根因。")}</p>')
    protocol = data['diagnosis_protocol']
    steps = ''.join(f'<li>{e(step[language])}</li>' for step in protocol['steps'])
    effects = ([protocol['effect_evidence']] if protocol.get('effect_evidence') else [])
    effects += protocol.get('additional_effect_evidence', [])
    effect_html = ''
    for effect in effects:
        developer = effect.get('developer_report_url')
        developer_link = (f' · <a href="{e(developer)}">{tr("Developer report", "开发者结果")}</a>'
                          if developer else '')
        effect_html += (
            f'<p><strong>{tr("Checked attribution example", "已核验的归因示例")}</strong> · '
            f'<a href="{e(effect["case_path"])}">{e(effect["reference"])}</a><br>'
            f'{e(effect["summary"][language])} '
            f'<a href="{prefix}{e(effect["evidence_path"])}">{tr("Audit data", "核验数据")}</a>{developer_link}</p>'
            f'<p class="review-meta">{e(effect["limits"][language])}</p>'
        )
    abi_html = ''
    if abi := data.get('abi_examples'):
        examples = []
        for case in abi['cases']:
            evidence_path = case.get('evidence_path')
            evidence_link = (f' <a href="{e(prefix + evidence_path)}">'
                             f'{tr("Instruction evidence", "指令证据")}</a>' if evidence_path else '')
            examples.append(f'<li><a href="{e(case["url"])}">{e(case["reference"])}</a> '
                            f'{e(case["summary"][language])}{evidence_link}</li>')
        abi_html = (
            f'<section class="diagnosis-protocol" id="cxx-abi-examples">'
            f'<h2>{tr("C++ ABI examples from machine code", "基于机器码的 C++ ABI 案例")}</h2>'
            f'<p>{e(abi["scope"][language])} <a href="{e(prefix + abi["evidence_path"])}">'
            f'{tr("Earlier ELF checks", "早期 ELF 核查")}</a></p><ul>{"".join(examples)}</ul></section>'
        )
    body = f'''<article class="wrap research open-review">
      <h1>{title}</h1>
      <p class="review-meta">{description} <a href="{prefix}data/open-root-cause-review.json">{tr('Review records', '审阅记录')}</a></p>
      <p>{e(data['criteria'][language])}</p>
      {render_collection(data, language)}
      {refresh_html}
      {screening_html}
      <p class="review-meta">{tr('Initial review snapshot', '初次审阅快照')}：{e(data['reviewed_at'])} · {tr('Per-entry source-check times are shown where recorded. Each entry retains its own evidence limits; tracker-state polling does not re-review the complete discussion or validate a repair.', '已记录的逐条来源检查时间见展开详情。各条目保留原审阅范围；tracker 状态轮询不等于重新审阅完整讨论或验证修复。')}</p>
      <div class="review-scroll" id="issues"><table>
        <thead><tr><th>Issue</th><th>{tr('Language / execution', '语言／执行机制')}</th><th>{tr('Question, CoroPerf contribution and evidence', '问题、coroperf 价值与证据')}</th><th>{tr('Status / next step', '状态／下一步')}</th></tr></thead>
        <tbody>{''.join(rows)}</tbody>
      </table></div>
      {archive_html}
      {abi_html}
      <section class="diagnosis-protocol"><h2>{tr('How to demonstrate faster diagnosis', '怎样证明能更快定位')}</h2>
        <p>{e(protocol['claim'][language])}</p><ol>{steps}</ol>
        <p class="review-meta">{e(protocol['measurement_status'][language])}</p>
        {effect_html}
      </section>
    </article>'''
    return document('open-issues.html', title, description, body, language).replace(
        '</head>', f'<link rel="stylesheet" href="{prefix}assets/open-issues.css">\n</head>')


def main():
    data = json.loads((ROOT / 'data/open-root-cause-review.json').read_text(encoding='utf-8'))
    validate(data)
    queue_path = ROOT / 'data/unfixed-open-issues-20261206.json'
    queue = json.loads(queue_path.read_text(encoding='utf-8')) if queue_path.exists() else None
    for language, prefix in [('en', ''), ('zh-CN', 'zh-cn/')]:
        output = render(data, language)
        if queue is not None:
            from build_unfixed_open_issues import render as render_unfixed
            output = render_unfixed(output, queue, language, data)
        (ROOT / prefix / 'open-issues.html').write_text(output, encoding='utf-8')
    print('Built open-issues.html and zh-cn/open-issues.html')


if __name__ == '__main__':
    main()
