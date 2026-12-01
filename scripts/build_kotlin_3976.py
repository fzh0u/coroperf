"""Render the bounded Kotlin/JS investigation from checked evidence."""
from html import escape as e
import json
from pathlib import Path

from build import document

ROOT = Path(__file__).resolve().parents[1]


def render(case, language):
    zh = language == 'zh-CN'
    def tr(en, cn):
        return cn if zh else en
    def text(key):
        return e(case[key][language])
    prefix = '../../' if zh else '../'
    evidence = prefix + 'data/investigations/kotlin-3976-evidence/'
    rows = ''.join('<tr>' + ''.join(f'<td>{e(row[k][language])}</td>'
                                  for k in ['name', 'baseline', 'control']) + '</tr>'
                   for row in case['rows'])
    chains = []
    for trace in case['selected_traces']:
        entries = ''.join(f'<tr><td><code>{e(row["event"])}</code></td>'
                          f'<td>{e(row["active"])} · {e(row["active_id"] or "—")}</td>'
                          f'<td>{e(row["failure_id"] or "—")}</td></tr>'
                          for row in trace['observations'])
        heading = tr('Original completion', '原入口 completion') if trace['label'] == 'baseline' else tr('Entry-only control', '只改变入口的对照')
        chains.append(f'<h3>{heading} · {tr("exit", "退出码")} {trace["exit_code"]}</h3>'
                      f'<div class="review-scroll"><table><thead><tr><th>{tr("Observed event", "观测事件")}</th>'
                      f'<th>{tr("Executing instance", "执行实例")}</th><th>Error ID</th></tr></thead>'
                      f'<tbody>{entries}</tbody></table></div>')
    stack_views = []
    for stack in case['selected_stacks']:
        frames = []
        for frame in stack['frames']:
            if isinstance(frame, str):
                frames.append(frame)
            else:
                location = frame.get('file', '')
                if frame.get('line'):
                    location += ':' + str(frame['line'])
                frames.append(str(frame.get('function', '[unknown]')) + (' · ' + location if location else ''))
        heading = (tr('Earlier main failure observation', '先前 main 失败时的观测') if stack['label'] == 'state_machine_throw'
                   else tr('Physical stack at the resumer catch', '恢复方 catch 时的物理栈'))
        stack_views.append(f'<details><summary>{heading} · record {e(stack["record_id"])}</summary>'
                           f'<pre style="white-space:pre-wrap;overflow-wrap:anywhere">{e(chr(10).join(frames))}</pre></details>')
    sources = ''.join(f'<li><a href="{e(row["url"])}">{e(row["title"])}</a></li>' for row in case['sources'])
    downloads = ''.join(f'<li><a href="{e(evidence + name)}">{e(name)}</a></li>' for name in
                        ['verification.json','workaround-verification.json','application-workaround.patch','Workaround.kt','source-review.json','README.md','observer.js',
                         'representative/analysis/graph.json','kotlin-3976-evidence.zip'])
    metrics = case['metrics']
    body = f'''<article class="wrap research open-review">
      <section class="block"><a href="../open-issues.html">{tr('Back to Open Issues', '返回 Open Issues')}</a>
        <h1>{text('title')}</h1><p>{text('result_summary')}</p>
        <p><a href="{e(case['url'])}">{tr('Upstream report', '上游报告')}</a> · {e(case['checked_at'])}</p>
      </section>
      <section class="block"><h2>{tr('Root cause', '根因')}</h2><p>{text('root_cause')}</p>
        <p>{text('source_review')}</p><ul>{sources}</ul>
      </section>
      <section class="block"><h2>{tr('Original program and controls', '原例与对照')}</h2>
        <p>{e(case['environment'])}</p><p>{text('control_scope')}</p>
        <div class="review-scroll"><table><thead><tr><th>{tr('Program', '程序')}</th>
        <th>{tr('Original entry completion', '原入口 completion')}</th>
        <th>{tr('Entry-only scheduling control', '只改变入口失败交付的对照')}</th></tr></thead><tbody>{rows}</tbody></table></div>
        <p>{metrics['trace_protocol_runs']} {tr('trace-protocol executions plus', '次主对照执行，另加')} {metrics['application_workaround_runs']} {tr('source-workaround executions', '次源码 workaround 执行')} · {metrics['captures']} {tr('captures', '份采集')} ·
        {metrics['corrupt_evidence_controls_rejected']} {tr('corrupted-evidence controls rejected', '项破坏证据对照被拒绝')}</p>
      </section>
      <section class="block"><h2>{tr('What CoroPerf retains', 'CoroPerf 保留的证据')}</h2>
        <p>{text('observed_addition')}</p>
        <p>{tr('The following two traces are different processes. IDs are local to each process. A failure ID shared within a trace denotes the exact same Error object, not a matched message.', '以下两份轨迹来自不同进程，ID 在各自进程内有效。同一轨迹中的相同 failure ID 表示同一个 Error 对象，不是按消息文字匹配。')}</p>
        {''.join(chains)}
        <p>{tr('The two stack observations below are historical observations, not simultaneous physical frames. Their instance and Error identities connect them.', '下面两份栈是先后发生的观测，并非同时存在的物理帧；它们通过实例与 Error 身份关联。')}</p>
        {''.join(stack_views)}
      </section>
      <section class="block"><h2>{tr('Repair direction and remaining checks', '修复方向与待补检查')}</h2>
        <p>{text('repair_status')}</p><p>{text('application_workaround')}</p><p>{text('fix_plan')}</p><p>{text('limits')}</p>
        <ul>{downloads}</ul>
      </section></article>'''
    return document('investigations/kotlin-3976.html', case['title'][language],
                    case['result_summary'][language], body, language).replace(
                        '</head>', f'<link rel="stylesheet" href="{prefix}assets/open-issues.css">\n</head>')


def main():
    case = json.loads((ROOT / 'data/investigations/kotlin-3976.json').read_text(encoding='utf-8'))
    for language, prefix in [('en', ''), ('zh-CN', 'zh-cn/')]:
        destination = ROOT / prefix / 'investigations/kotlin-3976.html'
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(render(case, language), encoding='utf-8')
    print('Built bilingual Kotlin #3976 investigation pages')


if __name__ == '__main__':
    main()
