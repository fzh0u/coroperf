"""Render the scoped Waiter diagnosis in the existing bilingual website."""
from html import escape as e
import json
from pathlib import Path
from build import document

ROOT=Path(__file__).resolve().parents[1]


def render(case,language):
    zh=language=='zh-CN'
    def tr(en,cn):return cn if zh else en
    def text(key):return e(case[key][language])
    prefix='../../' if zh else '../'
    evidence=prefix+'data/investigations/gevent-1959-evidence/'
    before,after=case['selected']
    rows=[]
    for label,left,right in [
        (tr('Greenlet instance','Greenlet 实例'),before['raw_worker'],after['raw_worker']),
        (tr('Outer waiter','外层 waiter'),before['outer_waiter'],after['outer_waiter']),
        (tr('Inner waiter','内层 waiter'),before['inner_waiter'],after['inner_waiter']),
        (tr('Outer callback receiver','外层回调接收者'),tr('Worker','Worker'),tr('None: save value','无：保存值')),
        (tr('Inner callback receiver','内层回调接收者'),tr('None: save value','无：保存值'),tr('Worker','Worker')),
        (tr('Outer value saved at trace end','轨迹结束时外层已保存值'),tr('No','否'),tr('Yes','是')),
        (tr('Worker finished','Worker 已结束'),tr('No','否'),tr('Yes','是')),
    ]:
        rows.append(f'<tr><th scope="row">{e(label)}</th><td>{e(str(left))}</td><td>{e(str(right))}</td></tr>')
    sections=''.join(f'<section class="block"><h2>{tr(en,cn)}</h2><p>{text(key)}</p></section>' for key,en,cn in [
        ('controls','Unchanged original and ordinary controls','未改动原例与普通对照'),
        ('attribution','CoroPerf instance evidence','CoroPerf 实例证据'),
        ('protocol','What the controlled capture measures','受控采集实际测量的内容'),
        ('repair','Repair and contribution','修复与贡献'),
        ('tests','Regression outcomes','回归结果')])
    downloads=''.join(f'<li><a href="{e(evidence+name)}">{e(name)}</a></li>' for name in case['artifacts'])
    body=f'''<article class="wrap research open-review">
      <section class="block"><a href="../open-issues.html">{tr('Back to Open Issues','返回 Open Issues')}</a>
        <h1>{text('title')}</h1><p>{text('summary')}</p>
        <p><a href="{e(case['url'])}">{tr('Upstream issue and reporter analysis','上游 issue 与报告者分析')}</a> · {e(case['checked_at'])}</p></section>
      <section class="block"><h2>{tr('Wakeup mechanism','唤醒机制')}</h2><p>{text('cause')}</p>
        <p><a href="https://github.com/gevent/gevent/blob/08f09eda118b6ee050f93fe645711f5d7051c2ed/src/gevent/_waiter.py">{tr('Pinned upstream Waiter source','固定版本的上游 Waiter 源码')}</a></p></section>
      <section class="block"><h2>{tr('Two representative controlled captures','两份代表性受控采集')}</h2>
        <p>{tr('Each column is a separate process; identities are joined within that process.','每列为独立进程，只在同一进程内关联身份。')}</p>
        <div class="review-scroll"><table><thead><tr><th>{tr('Observation','观测')}</th><th>{tr('Baseline','原版')}</th><th>{tr('Final repair','最终修复')}</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div></section>
      {sections}
      <section class="block"><h2>{tr('Remaining scope and downloads','待核对范围与下载')}</h2><p>{text('limits')}</p><ul>{downloads}</ul></section>
      </article>'''
    return document('investigations/gevent-1959.html',case['title'][language],case['summary'][language],body,language).replace(
        '</head>',f'<link rel="stylesheet" href="{prefix}assets/open-issues.css">\n</head>')


def main():
    case=json.loads((ROOT/'data/investigations/gevent-1959.json').read_text())
    for language,prefix in [('en',''),('zh-CN','zh-cn/')]:
        path=ROOT/prefix/'investigations/gevent-1959.html';path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(render(case,language))
    print('Built bilingual gevent1959 report')


if __name__=='__main__':
    main()
