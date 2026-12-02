"""Render the scoped stdexec shutdown reconstruction in both languages."""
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
    evidence = prefix + 'data/investigations/stdexec-1909-evidence/'
    first, control = case['selected']
    rows = []
    for name, before, after in [
        (tr('Timer frame', 'timer frame'), first['roles']['timer'], control['roles']['timer']),
        (tr('Associated task frame', 'associated task frame'), first['roles']['associated'], control['roles']['associated']),
        ('Scope', first['scope'], control['scope']),
        ('Scheduler', first['scheduler'], control['scheduler']),
        (tr('Pending job generation', '等待中的 job 代次'), first['pending_job'], control['pending_job']),
        (tr('Pending operation state', '等待中的 operation state'), first['pending_opstate'], control['pending_opstate']),
        (tr('Association count before cleanup', '清理前 association 数量'), first['association_count_before_cleanup'], control['association_count_before_cleanup']),
        (tr('Join completed before cleanup', '清理前 join 已完成'), tr('No', '否'), tr('Yes', '是')),
        (tr('First resumed instance on cleanup', '清理时首个恢复实例'), tr('Timer task', 'timer task'), tr('Restore-original-scheduler helper', '返回原 scheduler 的 helper')),
    ]:
        rows.append(f'<tr><th scope="row">{e(str(name))}</th><td>{e(str(before))}</td><td>{e(str(after))}</td></tr>')
    sources = ' · '.join(f'<a href="{e(row["url"])}">{e(row["title"])}</a>' for row in case['source_links'])
    downloads = ''.join(f'<li><a href="{e(evidence + name)}">{e(name)}</a></li>' for name in case['artifacts'])
    sections = ''.join(f'<section class="block"><h2>{tr(en, cn)}</h2><p>{text(key)}</p></section>' for key, en, cn in [
        ('controls', 'Four forms and bounded cleanup', '四种写法与有界清理'),
        ('scope', 'What was reconstructed', '实际重建的配置'),
        ('coroperf', 'CoroPerf instance evidence', 'CoroPerf 实例证据'),
        ('selection', 'Compiler frames and explicit resource bridges', '编译器 frame 与显式资源桥'),
        ('tool_repair', 'CoroPerf masked-dispatch repair', 'CoroPerf 掩码分派修复'),
        ('repair', 'Application shutdown solution', '应用关停方案'),
    ])
    body = f'''<article class="wrap research open-review">
      <section class="block"><a href="../open-issues.html">{tr('Back to Open Issues', '返回 Open Issues')}</a>
        <h1>{text('title')}</h1><p>{text('summary')}</p>
        <p><a href="{e(case['url'])}">{tr('Upstream issue and discussion', '上游 issue 与讨论')}</a> · {e(case['checked_at'])}</p></section>
      <section class="block"><h2>{tr('Current-source mechanism', '当前源码下的机制')}</h2><p>{text('cause')}</p><p>{sources}</p></section>
      <section class="block"><h2>{tr('Concrete identities in two captures', '两份采集中的具体身份')}</h2>
        <p>{tr('Each column is a separate process. Identities are matched within that process; addresses are not compared across columns.', '每列是独立进程，只在同一进程内匹配身份，不跨列比较地址。')}</p>
        <div class="review-scroll"><table><thead><tr><th>{tr('Observation', '观测')}</th><th>starts_on(inline, associate(...))</th>
        <th>reschedule_coroutine_on(inline)</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div></section>
      {sections}
      <section class="block"><h2>{tr('Remaining scope and downloads', '待核对范围与下载')}</h2><p>{text('limits')}</p><ul>{downloads}</ul></section>
      </article>'''
    return document('investigations/stdexec-1909.html', case['title'][language], case['summary'][language], body, language).replace(
        '</head>', f'<link rel="stylesheet" href="{prefix}assets/open-issues.css">\n</head>')


def main():
    case = json.loads((ROOT / 'data/investigations/stdexec-1909.json').read_text())
    for language, prefix in [('en', ''), ('zh-CN', 'zh-cn/')]:
        path = ROOT / prefix / 'investigations/stdexec-1909.html'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render(case, language), encoding='utf-8')
    print('Built bilingual stdexec1909 current-source reconstruction')


if __name__ == '__main__':
    main()
