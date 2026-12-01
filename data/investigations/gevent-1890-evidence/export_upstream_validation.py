"""Verify and export current-upstream PR material and raw regression evidence."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess


ROOT = Path(__file__).resolve().parents[3]
SOURCE = Path(__file__).resolve().parent
RUNS = ROOT / 'perf-out/open-issue-debug/gevent-1890'
BASE = '08f09eda118b6ee050f93fe645711f5d7051c2ed'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--site', required=True, type=Path)
    args = parser.parse_args()
    target = args.site.resolve() / 'data/investigations/gevent-1890-evidence'
    target.mkdir(parents=True, exist_ok=True)
    captures = RUNS / 'current-head-validation'
    baseline = json.loads((captures / 'baseline.json').read_text(encoding='utf-8'))
    patched = json.loads((captures / 'patched.json').read_text(encoding='utf-8'))
    for receipt in (baseline, patched):
        assert receipt['revision'] == BASE
        assert all(row['tests'] == 34 for row in receipt['runs'])
    resolution = 'test_resolution (gevent.tests.test__core_timer.TestTimerResolution.test_resolution)'
    regressions = ['test_restart_after_expiration_uses_full_delay (gevent.tests.test__timeout.Test.test_restart_after_expiration_uses_full_delay)',
                   'test_restart_uses_full_delay (gevent.tests.test__timeout.Test.test_restart_uses_full_delay)']
    for before, after in zip(baseline['runs'], patched['runs']):
        assert before['backend'] == after['backend']
        backend = after['backend']
        expected = [resolution] if backend == 'libev-cext' else []
        assert after['failures'] == expected
        assert before['failures'] == (regressions if backend != 'libuv' else []) + expected
        assert after['returncode'] == (1 if expected else 0)
        assert before['returncode'] == (0 if backend == 'libuv' else 1)
    spec = importlib.util.spec_from_file_location('restart_verifier', SOURCE / 'verify.py')
    verifier = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verifier)
    observations = [verifier.verify_run(captures / ('capture-' + backend), fresh=True)
                    for backend in ['libev-cext', 'libev-cffi', 'libuv']]
    assert (captures / 'upstream-program.log').read_text(encoding='utf-8').strip() == 'Safe'
    revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=RUNS / 'upstream', text=True).strip()
    patch = subprocess.check_output(['git', 'diff', '--binary', BASE, revision], cwd=RUNS / 'upstream')
    (SOURCE / 'upstream-pr.patch').write_bytes(patch)
    subprocess.run(['git', 'apply', '--reverse', '--check', str(SOURCE / 'upstream-pr.patch')],
                   cwd=RUNS / 'upstream', check=True)
    assert hashlib.sha256((RUNS / 'upstream/src/gevent/timeout.py').read_bytes()).hexdigest() == patched['source_sha256']['src/gevent/timeout.py']
    assert hashlib.sha256((RUNS / 'upstream/src/gevent/tests/test__timeout.py').read_bytes()).hexdigest() == patched['source_sha256']['src/gevent/tests/test__timeout.py']
    result = dict(checked_at=datetime.now(timezone.utc).isoformat(),
                  issue='https://github.com/gevent/gevent/issues/1890',
                  upstream_base=BASE, local_fix_commit=revision,
                  submission_state='prepared_not_submitted',
                  title='Reset the full Timeout interval when restarting a libev timer',
                  environment='Linux x86-64; CPython 3.13.15; greenlet 3.5.6; gevent 26.9.1.dev0 source build',
                  baseline=baseline, patched=patched, patched_captures=observations,
                  reporter_program_stdout='Safe',
                  legacy_evidence='verification.json',
                  scope='Local regression and timer attribution only. No upstream acceptance, production overhead or diagnosis speedup is established.',
                  artifacts={})
    artifacts = [(SOURCE / 'upstream-pr.patch', 'upstream-pr.patch'), (SOURCE / 'PR.md', 'PR.md'),
                 (SOURCE / 'run_upstream_validation.py', 'run_upstream_validation.py'),
                 (SOURCE / 'export_upstream_validation.py', 'export_upstream_validation.py'),
                 (captures / 'upstream-program.log', 'current-upstream/upstream-program.log')]
    for receipt in (baseline, patched):
        for row in receipt['runs']:
            path = captures / row['log']
            assert hashlib.sha256(path.read_bytes()).hexdigest() == row['log_sha256']
            artifacts.append((path, 'current-upstream/' + row['log']))
    for backend in ['libev-cext', 'libev-cffi', 'libuv']:
        for name in ['timer.json', 'events.json', 'analysis/graph.json']:
            relative = 'capture-' + backend + '/' + name
            artifacts.append((captures / relative, 'current-upstream/' + relative))
    for source, name in artifacts:
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
        result['artifacts'][name] = hashlib.sha256(destination.read_bytes()).hexdigest()
    for destination in [RUNS / 'current-head-validation.json', target / 'current-head-validation.json']:
        destination.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    queue_path = args.site.resolve() / 'data/open-root-cause-review.json'
    original = queue_path.read_text(encoding='utf-8')
    queue = json.loads(original)
    row = next(row for row in queue['candidates'] if row['id'] == 'gevent--gevent--1890')
    def pair(en, zh):
        return {'en': en, 'zh-CN': zh}
    row.update(
        patch=pair('The prepared PR patch creates a fresh watcher on restart, preserves the loop, reference flag and priority, and includes cancellation and natural-expiry regressions plus a changelog. It has not been submitted upstream.',
                   '已准备的 PR 补丁在重启时新建 watcher，保留 loop、引用标记和优先级，并含取消后重启、自然到期后重启的回归与 changelog。尚未向上游提交。'),
        validation=pair('A source build of master 08f09eda on Linux / CPython 3.13.15 runs four modules, 34 tests per backend. Both new regressions fail on unpatched libev-cext and libev-cffi. Patched libev-cffi and libuv pass 34/34; patched libev-cext passes 33/34, with only the existing timer-resolution assertion that also fails on the baseline. The unchanged reporter program prints Safe.',
                        'Linux / CPython 3.13.15 上源码构建 master 08f09eda，四个模块、每后端 34 项测试。两条新回归在原版 libev-cext、libev-cffi 上均失败。补丁后 libev-cffi、libuv 均 34/34 通过；libev-cext 为 33/34，仅余原版也失败的定时分辨率断言。报告者原程序打印 Safe。'),
        known=pair('Stopping libev changes the watcher deadline to its remaining delay. Reusing that watcher retains the old deadline; rearming after natural expiry can also deliver immediately. Timer observations and the hub throw identify the same greenlet.',
                   '停止 libev watcher 会把截止时间换算为剩余时长。复用 watcher 会保留原截止时间；自然到期后重新启动也会立即触发。定时器观测与 hub 异常投递对应同一个 greenlet。'),
        first_step=pair('Submit the prepared PR through an authenticated GitHub connection, then follow upstream review and CI.',
                        '通过已认证的 GitHub 连接提交已备齐的 PR，再跟进上游评审与 CI。'),
        source_review_path='data/investigations/gevent-1890-evidence/current-head-validation.json',
        repair_patch_path='data/investigations/gevent-1890-evidence/upstream-pr.patch',
        pr_preparation_path='data/investigations/gevent-1890-evidence/PR.md',
        pr_submission_state='prepared_not_submitted', local_fix_commit=revision)
    assert queue_path.read_text(encoding='utf-8') == original, 'Concurrent queue edit'
    queue_path.write_text(json.dumps(queue, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('Verified six 34-test runs, three captures and the exact committed patch; PR prepared, not submitted.')


if __name__ == '__main__':
    main()
