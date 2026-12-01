"""Export checked Kotlin/JS evidence and update only its investigation row."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import zipfile

ROOT = Path(__file__).resolve().parents[3]
SOURCE = Path(__file__).resolve().parent
OUTPUT = ROOT / 'perf-out/open-issue-debug/kotlin-3976'
ORIGINAL = ROOT / 'ccfa-workfiles/reviews/open-issues-20261201-continuation/runs/kotlinx.coroutines-3976'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pair(en, zh):
    return {'en': en, 'zh-CN': zh}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--site', required=True, type=Path)
    args = parser.parse_args()
    site = args.site.resolve()
    target = site / 'data/investigations/kotlin-3976-evidence'
    target.mkdir(parents=True, exist_ok=True)
    result = read(OUTPUT / 'verification.json')
    for relative, expected in result['evidence_sha256'].items():
        assert digest(OUTPUT / relative) == expected, relative
    execution = read(OUTPUT / 'execution.json')
    for relative, expected in execution['source_sha256'].items():
        assert digest(ROOT / relative) == expected, relative
    workaround = read(OUTPUT / 'application-workaround/verification.json')
    assert digest(ROOT / workaround['source_path']) == workaround['source_sha256']
    assert len(workaround['runs']) == 3 and all(r['returncode'] == 1 for r in workaround['runs'])
    for relative, expected in workaround['sha256'].items():
        assert digest(OUTPUT / 'application-workaround' / relative) == expected, relative
    review = read(OUTPUT / 'source/current-review-receipt.json')
    issue = read(OUTPUT / 'source/issue.json')
    assert issue['state'] == 'open'
    for row in review:
        assert digest(OUTPUT / 'source' / (row['name'] + '.json')) == row['sha256']
    baseline = OUTPUT / 'trials/original-exception-baseline-observed-1'
    controlled = OUTPUT / 'trials/original-exception-entry-control-observed-1'
    selected = []
    for label, directory in [('baseline', baseline), ('entry-control', controlled)]:
        raw = read(directory / 'events.json')
        roles = {r['raw_id']: r['role'] for r in raw['events'] if r['kind'] == 'create'}
        semantic = read(directory / 'semantic.json')
        selected.append(dict(label=label, exit_code=semantic['exit_code'], observations=[
            dict(event=r['event'], failure_id=r['failure_id'],
                 active=roles.get(r['active_coroutine_id'], 'host callback'),
                 active_id=r['active_coroutine_id']) for r in semantic['observations']
            if r['event'] != 'lambda_copy']))
    graph = read(baseline / 'analysis/graph.json')
    stacks = []
    for label in ['state_machine_throw', 'resumer_caught']:
        sample = next(r for r in graph['segments'] if r.get('label') == label)
        stacks.append(dict(label=label, record_id=sample['id'], instance=sample['coroutine_id'],
                           frames=sample['frames']))
    report = dict(slug='kotlin-3976', url=issue['html_url'], checked_at=result['checked_at'],
        title=pair('Kotlin/JS #3976: an entry failure returns to the resumer',
                   'Kotlin/JS #3976：入口失败为何回到恢复方'),
        result_summary=pair('The historical Node reproducer is diagnosed locally. The same Error passes through main, its entry completion and the resumer catch. An entry-only scheduling control restores host reporting; a compiler source repair remains pending.',
                            '已在本地定位历史 Node 复现：同一 Error 依次经过 main、入口 completion 和恢复方 catch。只改变入口失败交付的对照恢复了宿主报告，编译器源码修复仍待完成。'),
        root_cause=pair('The compiler starts suspend main with EmptyContinuation and EmptyCoroutineContext. With no dispatcher interceptor, CancellableContinuationImpl resumes the main state machine inline. The failed state machine passes its result to EmptyContinuation, whose getOrThrow synchronously throws on the resumer’s stack.',
                        '编译器用 EmptyContinuation 和 EmptyCoroutineContext 启动 suspend main。没有 dispatcher interceptor 时，CancellableContinuationImpl 内联恢复 main 状态机。失败状态机把结果交给 EmptyContinuation，其 getOrThrow 在恢复方调用栈上同步抛出。'),
        observed_addition=pair('The explicit constructor, state-machine, lambda-copy and entry observers preserve continuation identity and failure-object identity. CoroPerf connects 147 observations to their executing instances and records 24 template-to-execution origin edges across 24 captures. At the resumer catch, the earlier main activation has already ended; its failure observation remains available in the graph.',
                               '显式构造、状态机、lambda-copy 和入口观察点保存 continuation 身份与异常对象身份。24 份采集中，CoroPerf 将 147 条观测归到对应执行实例，并记录 24 条模板到执行副本的来源边。恢复方 catch 发生时，先前 main 激活已结束，其失败观测仍保留在图中。'),
        control_scope=pair('The original reporter source is unchanged. The observed variant augments its pinned generated JavaScript. Regression.kt is a separately labelled adaptation with handled-error and success paths. Every row below has three executions per variant.',
                           '报告者源码未修改；带观测版本在其固定生成 JavaScript 上加观察点。Regression.kt 是单独标记的适配，增加已处理异常与成功路径。下表每个配置各执行三次。'),
        rows=[dict(name=pair('Original source, no observers', '原始源码，无观察点'),
                   baseline=pair('3/3 resumer catch; exit 0', '3/3 恢复方捕获，退出 0'), control=pair('Not run', '未执行')),
              dict(name=pair('Original bundle + observers', '原生成产物＋观察点'),
                   baseline=pair('3/3 resumer catch; exit 0', '3/3 恢复方捕获，退出 0'),
                   control=pair('3/3 resumer returns; host reports same Error; exit 1', '3/3 恢复方返回；宿主报告同一 Error，退出 1')),
              dict(name=pair('Adapted unhandled failure', '适配：未处理异常'),
                   baseline=pair('3/3 resumer catch; exit 0', '3/3 恢复方捕获，退出 0'),
                   control=pair('3/3 resumer returns; host reports; exit 1', '3/3 恢复方返回；宿主报告，退出 1')),
              dict(name=pair('Adapted handled failure', '适配：main 处理异常'),
                   baseline=pair('3/3 main handles; exit 0', '3/3 main 处理，退出 0'),
                   control=pair('3/3 main handles; exit 0', '3/3 main 处理，退出 0')),
              dict(name=pair('Adapted success', '适配：成功恢复'),
                   baseline=pair('3/3 complete; exit 0', '3/3 完成，退出 0'),
                   control=pair('3/3 complete; exit 0', '3/3 完成，退出 0'))],
        environment='Kotlin/JS 1.9.21 IR · kotlinx.coroutines 1.7.3 · Node 18.20.8 · Linux x86-64 · OpenJDK 21.0.1 compiler host',
        repair_status=pair('The tested control changes only the selected entry singleton: on failure it schedules the original completion with setTimeout. uncaughtExceptionMonitor observes the host failure without handling it or forcing process exit. This is a generated-code counterfactual, not a source-built compiler fix.',
                           '实测对照只改选中产物的入口 singleton：失败时通过 setTimeout 调用原 completion。uncaughtExceptionMonitor 只观察宿主异常，没有吞掉异常或强制退出。这是生成产物上的干预对照，尚非源码构建的编译器修复。'),
        application_workaround=pair('A separate source-compiled application workaround retains the reporter’s coroutine body, renames suspend main to runMain, and uses an ordinary main with an explicit failure completion. It reports failures through setTimeout. All three Node runs bypass the resumer catch and exit 1 with the host-reported exception. It changes the application entry, not the compiler or library; browser execution is untested.',
                                    '另已源码构建应用侧 workaround：保留报告者协程主体，将 suspend main 改名为 runMain，由普通 main 配置显式失败 completion，通过 setTimeout 报告失败。三次 Node 执行均不再进入恢复方 catch，宿主报告异常并退出 1。它修改应用入口，未修改编译器或库；尚未执行浏览器验证。'),
        fix_plan=pair('Introduce a dedicated suspend-main failure completion at the compiler’s entry-selection boundary, with host error delivery that preserves the original exception and does not throw through the resumer. Before a source PR, check other EmptyContinuation callers, timer-free hosts, synchronous startup failures, Node/browser behavior and user-installed global error handlers.',
                      '在编译器入口选择边界引入 suspend-main 专用的失败 completion，经宿主路径交付原始异常，避免沿恢复方调用栈抛出。源码 PR 前需检查 EmptyContinuation 其他调用方、无 timer 宿主、同步启动失败、Node／浏览器及用户安装的全局错误处理器。'),
        limits=pair('The result covers the named historical compiler/library and Node build, two selected state machines and their explicit bridges. Nine corrupted-evidence controls are rejected. Capture loss is not independently measured. Current-compiler execution, browser behavior, production overhead, diagnosis speedup and upstream acceptance are unverified.',
                    '结果覆盖所列历史编译器／库与 Node 构建、两类选定状态机及其显式 bridge。九项破坏证据的对照全部被拒绝；未独立测量采集丢失。尚未验证当前编译器执行、浏览器行为、生产开销、定位提速或上游接收。'),
        source_review=pair('The issue is open with no comments. Scoped GitHub PR searches found no issue-number match; the EmptyContinuation and suspend-main searches returned Wasm and JVM changes. This screen does not exhaust Kotlin YouTrack or establish first discovery.',
                           'Issue 仍开放且没有评论。定向 GitHub PR 搜索未找到该编号的匹配；EmptyContinuation 与 suspend-main 搜索返回 Wasm、JVM 改动。本次筛查不穷尽 Kotlin YouTrack，也不证明首次发现。'),
        sources=[dict(title='Upstream report', url=issue['html_url']),
                 dict(title='Kotlin 1.9.21 EmptyContinuation', url='https://github.com/JetBrains/kotlin/blob/v1.9.21/libraries/stdlib/js/src/kotlin/coroutines/js/internal/EmptyContinuation.kt'),
                 dict(title='Compiler entry argument selection', url='https://github.com/JetBrains/kotlin/blob/v1.9.21/compiler/ir/backend.js/src/org/jetbrains/kotlin/ir/backend/js/transformers/irToJs/IrModuleToJsTransformer.kt#L485-L501')],
        metrics={k:result[k] for k in ['measured_runs','captures','attributed_samples','explicit_lambda_copy_edges','corrupt_evidence_controls_rejected']},
        selected_traces=selected, selected_stacks=stacks, artifact_sha256={})
    report['metrics'].update(measured_runs=result['measured_runs']+len(workaround['runs']),
                             trace_protocol_runs=result['measured_runs'],application_workaround_runs=len(workaround['runs']))
    copies = [(OUTPUT / 'verification.json', 'verification.json'),
              (OUTPUT / 'source/current-review-receipt.json', 'source-review.json'),
              (OUTPUT / 'application-workaround/verification.json','workaround-verification.json')]
    copies += [(SOURCE / name, name) for name in ['README.md','observer.js','instrument.py','Regression.kt','run_case.py','verify.py','export_report.py','Workaround.kt','application-workaround.patch','build_workaround.py']]
    copies += [(baseline / name, 'representative/' + name) for name in ['events.json','semantic.json','analysis/graph.json']]
    for origin, name in copies:
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(origin, destination)
    archive = target / 'kotlin-3976-evidence.zip'
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as bundle:
        for relative, expected in result['evidence_sha256'].items():
            bundle.write(OUTPUT / relative, relative)
        for path in (OUTPUT / 'application-workaround').iterdir():
            if path.is_file():bundle.write(path,'application-workaround/' + path.name)
        bundle.write(OUTPUT / 'verification.json', 'verification.json')
        for path in SOURCE.iterdir():
            if path.is_file():bundle.write(path, 'source/' + path.name)
        for path in (OUTPUT / 'source').iterdir():
            if path.is_file() and path.suffix in {'.json','.kt'}:bundle.write(path,'upstream/' + path.name)
        for path,name in [(ORIGINAL / 'Repro.kt','original/Repro.kt'),(ORIGINAL / 'js/repro.js','original/repro.js'),
                          (OUTPUT / 'build/controlled/regression.js','controlled/regression.js'),
                          (OUTPUT / 'build/controlled-build.json','controlled/build-command.json'),
                          (OUTPUT / 'source/1.9.21/EmptyContinuation.kt','upstream/EmptyContinuation-1.9.21.kt')]:
            bundle.write(path,name)
    for path in target.rglob('*'):
        if path.is_file():report['artifact_sha256'][str(path.relative_to(target))]=digest(path)
    (site / 'data/investigations/kotlin-3976.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    queue_path=site/'data/open-root-cause-review.json'
    original=queue_path.read_text(encoding='utf-8');queue=json.loads(original)
    row=next(r for r in queue['candidates'] if r['id']=='kotlin--kotlinx.coroutines--3976')
    row.update(stage='diagnosed',new_execution=True,root_cause_confirmed=True,
        investigation_path='investigations/kotlin-3976.html',known=report['root_cause'],
        patch=pair('An entry-only scheduling control moves the same Error to host reporting while the resumer returns. A source-compiled application-entry workaround also passes three Node checks. A compiler/runtime source repair is proposed but not implemented or submitted.',
                   '只改变入口失败交付的对照使恢复方正常返回，同一 Error 转由宿主报告。另有源码构建的应用入口 workaround，通过三次 Node 检验。已提出编译器／runtime 源码修复方向，尚未实现或提交。'),
        coroperf_addition=report['observed_addition'],limits=report['limits'],validation=report['control_scope'],
        required_evidence=pair('Collected continuation/delegate/completion object identity, exception identity, selected constructor and activation intervals, and lambda-copy origin bridges.',
                               '已采集 continuation／delegate／completion 对象身份、异常身份、选定构造与激活区间，以及 lambda-copy 来源 bridge。'),
        diagnosis_result=report['result_summary'],
        first_step=pair('Implement the compiler/runtime entry-specific repair and validate its host error-delivery policy before preparing a source PR.',
                        '实现编译器／runtime 入口专用修复，验证宿主异常交付策略后再准备源码 PR。'),
        source_review_path='data/investigations/kotlin-3976-evidence/verification.json',
        last_source_check=review[-1]['checked_at'],last_status_check=review[0]['checked_at'],
        last_upstream_activity=issue['updated_at'],upstream_comment_count=issue['comments'],
        status_check_method='GitHub issue API',upstream_state=issue['state'],
        local_counterfactual_validated=True,application_workaround_validated=True,compiler_source_repair_validated=False,
        fix_screen='local_entry_counterfactual_and_application_workaround_validated_compiler_repair_pending')
    row.pop('source_repair_validated',None)
    queue['candidates']=[r for r in queue['candidates'] if r['id']!=row['id']]
    index=next((i for i,r in enumerate(queue['candidates']) if r['stage']!='diagnosed'),len(queue['candidates']))
    queue['candidates'].insert(index,row)
    queue['diagnosis_protocol']['status']='three_local_causes_validated_repair_scopes_differ'
    queue['diagnosis_protocol']['measurement_status']=pair(
        'Asio1720 and gevent1890 have local cause and source-repair evidence. Kotlin3976 has a local cause, an entry-only generated-code counterfactual (27 runs) and a source-compiled application workaround (3 runs); a compiler repair is pending. Diagnosis-time and overhead measurements remain pending.',
        'Asio1720 与 gevent1890 已有本地根因及源码修复证据。Kotlin3976 已有本地根因、仅改变生成产物入口的干预对照（27 次）及源码构建的应用 workaround（3 次），编译器修复仍待完成。定位耗时和开销测量尚待完成。')
    queue['priority_note']=pair('Locally verified causes appear first, with source repairs distinguished from local counterfactuals. Pending investigations retain their own evidence limits.',
                                '已验证的本地根因排在前面，并区分源码修复与局部干预对照。待调查条目保留各自的证据范围。')
    assert queue_path.read_text(encoding='utf-8')==original,'Concurrent queue edit'
    queue_path.write_text(json.dumps(queue,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Exported checked Kotlin evidence; preserved unrelated queue entries; source repair remains pending.')


if __name__=='__main__':
    main()
