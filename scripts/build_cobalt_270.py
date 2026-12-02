"""Render the bounded Cobalt cancellation investigation in both languages."""
from html import escape as e
import json
from pathlib import Path
from build import document

ROOT=Path(__file__).resolve().parents[1]


def render(case,language):
    zh=language=='zh-CN'
    def tr(en,zh_text):return zh_text if zh else en
    def text(key):return e(case[key][language])
    prefix='../../' if zh else '../'
    evidence=prefix+'data/investigations/cobalt-270-evidence/'
    original,fixed=case['selected']
    boundaries=[('Parent slot passed by co_main','co_main 传入的 parent slot','parent_slot'),
                ('Composition source','composition source','source_slot'),
                ('Composition output slot','composition 输出 slot','output_slot'),
                ('Inner accept handler slot','内部 accept handler slot','inner_slot')]
    rows=''.join(f'<tr><th scope="row">{tr(en,cn)}</th><td><code>{e(original[key])}</code></td>'
                 f'<td><code>{e(fixed[key])}</code></td></tr>' for en,cn,key in boundaries)
    trials=''.join(f'<tr><th scope="row">{name}</th><td>{before}</td><td>{after}</td></tr>' for name,before,after in [
        ('SIGINT',tr('3/3 pending after 1s; cleanup connection completes accept','3/3 一秒后仍等待；清理连接使 accept 完成'),
                   tr('3/3 cancelled and exited','3/3 取消并退出')),
        ('SIGTERM',tr('3/3 pending after 1s; cleanup connection completes accept','3/3 一秒后仍等待；清理连接使 accept 完成'),
                    tr('3/3 cancelled and exited','3/3 取消并退出')),
        (tr('Healthy connection','正常连接'),tr('3/3 accepted and exited','3/3 接受连接并退出'),tr('3/3 accepted and exited','3/3 接受连接并退出'))])
    download_names=['verification.json','upstream-backport.patch','cancellation-fix.json','README.md',
                    'coroperf-graph.json','coroperf-summary.json','cancellation.jsonl','cobalt-270-evidence.zip']
    contribution=''
    if case.get('contribution'):
        change=case['contribution']
        paragraphs=''.join(f'<p>{e(change[key][language])}</p>' for key in ['summary','method','scope','status_text'])
        contribution=f'''<section class="block"><h2>{e(change['title'][language])}</h2>{paragraphs}
          <p>{tr('Checked','核验于')} {e(change['checked_at'])} ·
          {tr('Local test commit','本地测试提交')} <code>{e(change['local_commit'][:12])}</code></p></section>'''
        download_names += ['composition-cancellation-tests.patch','regression-PR.md','regression-verification.json',
                           'regression-validation.json','cobalt-270-regression-tests.zip']
    downloads=''.join(f'<li><a href="{e(evidence+name)}">{e(name)}</a></li>' for name in download_names)
    title=case['title'][language]
    body=f'''<article class="wrap research open-review">
      <section class="block"><a href="../open-issues.html">{tr('Back to Open Issues','返回 Open Issues')}</a>
        <h1>{e(title)}</h1><p>{text('summary')}</p>
        <p><a href="{e(case['url'])}">{tr('Upstream issue','上游 issue')}</a> ·
        <a href="{e(case['upstream_fix'])}">{tr('Existing upstream fix','已有上游修复')}</a> · {e(case['checked_at'])}</p>
      </section>
      <section class="block"><h2>{tr('Cause and repair history','原因与修复历史')}</h2><p>{text('cause')}</p><p>{text('repair')}</p></section>
      <section class="block"><h2>{tr('Unchanged application and controls','未改动的应用与对照')}</h2><p>{text('scope')}</p>
        <div class="review-scroll"><table><thead><tr><th>{tr('Condition','条件')}</th><th>{tr('Original1.90.0','原版1.90.0')}</th>
        <th>{tr('Upstream line backported','回移上游一行改动')}</th></tr></thead><tbody>{trials}</tbody></table></div>
      </section>
      <section class="block"><h2>{tr('Cancellation identities','取消身份链')}</h2>
        <p>{tr('Each column is a separate process; addresses are compared within a capture. The original and repaired representative PIDs are','每列是独立进程，只在同一采集内比较地址。原版和修复版代表性 PID 分别为')} {original['pid']} / {fixed['pid']}.</p>
        <div class="review-scroll"><table><thead><tr><th>{tr('Boundary','边界')}</th><th>{tr('Original','原版')}</th><th>{tr('Backport','回移版')}</th></tr></thead><tbody>{rows}</tbody></table></div>
        <p>{tr('The original signal reaches the parent slot with no handler. The backport connects that slot to the composition source and its output to the accept handler. The repaired capture observes all three emissions before the operation returns.','原版信号到达 parent slot 时已没有 handler。回移改动使该 slot 接入 composition source，再由其输出接入 accept handler。修复版采集在操作返回前观察到三段发出事件。')}</p>
      </section>
      <section class="block"><h2>{tr('CoroPerf evidence and extra observers','CoroPerf 证据与额外观察')}</h2><p>{text('coroperf')}</p><p>{text('extra')}</p></section>
      {contribution}
      <section class="block"><h2>{tr('Scope and downloads','范围与下载')}</h2><p>{text('limits')}</p><ul>{downloads}</ul></section>
      </article>'''
    return document('investigations/cobalt-270.html',title,case['summary'][language],body,language).replace(
        '</head>',f'<link rel="stylesheet" href="{prefix}assets/open-issues.css">\n</head>')


def main():
    case=json.loads((ROOT/'data/investigations/cobalt-270.json').read_text(encoding='utf-8'))
    for language,prefix in [('en',''),('zh-CN','zh-cn/')]:
        destination=ROOT/prefix/'investigations/cobalt-270.html';destination.parent.mkdir(parents=True,exist_ok=True)
        destination.write_text(render(case,language),encoding='utf-8')
    print('Built bilingual Cobalt270 investigation')


if __name__=='__main__':main()
