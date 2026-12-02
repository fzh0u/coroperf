"""Render the Asio closed-channel investigation in the existing site theme."""
from html import escape as e
import json
from pathlib import Path
from build import document

ROOT = Path(__file__).resolve().parents[1]


def render(case, language):
    zh = language == 'zh-CN'
    def tr(en, cn): return cn if zh else en
    def text(key): return e(case[key][language])
    prefix = '../../' if zh else '../'
    evidence = prefix + 'data/investigations/asio-1575-evidence/'
    old, repaired = case['selected']
    rows = []
    for label, before, after in [
        (tr('Channel implementation', 'Channel 实例'), old['channel'], repaired['channel']),
        (tr('Representative queued operation', '一个具体排队操作'), old['operation'], repaired['operation']),
        (tr('Source send coroutine', '源码发送协程'), old['frame'], repaired['frame']),
        (tr('Native awaiter chain', '原生 awaiter 链'), ' → '.join(old['awaiter_chain']), ' → '.join(repaired['awaiter_chain'])),
        (tr('Pending sends after close', 'close 后等待发送'), 50, 50),
        ('send_state / receive_state', 'closed / closed', 'closed / waiter'),
        (tr('Completion action', '完成动作'), 'post (2)', 'cancel (4)'),
        (tr('Completion error value', '完成错误码'), 0, 2),
    ]:
        rows.append(f'<tr><th scope="row">{e(str(label))}</th><td>{e(str(before))}</td><td>{e(str(after))}</td></tr>')
    matrix = []
    for label, values in [
        (tr('Close only', '仅 close'), [tr('Pending', '仍等待')] * 3),
        ('close → cancel', ['50 × 0', '50 × 2', '50 × 2']),
        (tr('Receive before close', 'close 前接收'), ['50 × 0'] * 3),
        (tr('Receive after close', 'close 后接收'), [tr('Pending', '仍等待'), '50 × 0', '50 × 0']),
    ]:
        matrix.append(f'<tr><th scope="row">{e(label)}</th>' + ''.join(f'<td>{e(v)}</td>' for v in values) + '</tr>')
    sections = ''.join(f'<section class="block"><h2>{tr(en, cn)}</h2><p>{text(key)}</p></section>' for key, en, cn in [
        ('scope', 'Executed environment', '实际执行环境'),
        ('coroperf', 'CoroPerf instance evidence', 'CoroPerf 实例证据'),
        ('instrumentation', 'Diagnostic gates and resource observations', '诊断门与资源观察点'),
        ('repair', 'Existing upstream solution', '已有上游修复'),
        ('contribution', 'New test contribution', '新增测试贡献'),
    ])
    links = ' · '.join(f'<a href="{e(link["url"])}">{e(link["title"])}</a>' for link in case['source_links'])
    downloads = ''.join(f'<li><a href="{e(evidence + name)}">{e(name)}</a></li>' for name in case['artifacts'])
    body = f'''<article class="wrap research open-review">
      <section class="block"><a href="../open-issues.html">{tr('Back to Open Issues', '返回 Open Issues')}</a>
        <h1>{text('title')}</h1><p>{text('summary')}</p>
        <p><a href="{e(case['url'])}">{tr('Upstream issue', '上游 issue')}</a> · {e(case['checked_at'])}</p></section>
      <section class="block"><h2>{tr('Local Linux mechanism', '本地 Linux 根因')}</h2><p>{text('cause')}</p><p>{links}</p></section>
      <section class="block"><h2>{tr('Ordinary execution controls', '普通执行对照')}</h2><p>{text('controls')}</p>
        <div class="review-scroll"><table><thead><tr><th>{tr('Action', '操作')}</th><th>Boost 1.87</th><th>{tr('Five-condition backport', '五条件回移')}</th><th>Asio a512954b</th></tr></thead><tbody>{''.join(matrix)}</tbody></table></div></section>
      <section class="block"><h2>{tr('Two representative captures', '两份代表性采集')}</h2>
        <p>{tr('Each column is a separate process. Addresses are matched within a process; no address equality across columns is expected. Representative JSON files are excerpts; complete graphs and snapshots are in the ZIP.', '每列为独立进程，只在同一进程内匹配地址。代表性 JSON 为摘录；完整图和快照保存在 ZIP 中。')}</p>
        <div class="review-scroll"><table><thead><tr><th>{tr('Observation', '观测')}</th><th>Boost 1.87</th><th>{tr('Five-condition backport', '五条件回移')}</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div></section>
      {sections}
      <section class="block"><h2>{tr('Remaining scope and downloads', '待核对范围与下载')}</h2><p>{text('limits')}</p><ul>{downloads}</ul></section>
      </article>'''
    return document('investigations/asio-1575.html', case['title'][language], case['summary'][language], body, language).replace(
        '</head>', f'<link rel="stylesheet" href="{prefix}assets/open-issues.css">\n</head>')


def main():
    case = json.loads((ROOT / 'data/investigations/asio-1575.json').read_text())
    for language, prefix in [('en', ''), ('zh-CN', 'zh-cn/')]:
        path = ROOT / prefix / 'investigations/asio-1575.html'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render(case, language))
    print('Built bilingual Asio1575 report')


if __name__ == '__main__':
    main()
