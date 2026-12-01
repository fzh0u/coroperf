"""Verify exception identity, continuation ownership and the entry control."""
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
OUTPUT = ROOT / 'perf-out/open-issue-debug/kotlin-3976'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_capture(spec, raw, semantic, graph):
    observations = semantic['observations']
    labels = [row['event'] for row in observations]
    by_name = {name: [row for row in observations if row['event'] == name] for name in labels}
    def one(name):
        assert len(by_name.get(name, [])) == 1, (spec['name'], name)
        return by_name[name][0]
    creates = [row for row in raw['events'] if row['kind'] == 'create']
    assert len(creates) == 2
    roles = {row['role']: row for row in creates}
    main, resumer = roles['main'], roles['resumer']
    assert main['raw_id'] != resumer['raw_id']
    assert resumer['parent_raw_id'] == main['raw_id'] and resumer['parent_status'] == 'linked'
    bridge = one('lambda_copy')
    assert bridge['copy_id'] == resumer['raw_id'] and bridge['parent_raw_id'] == main['raw_id']
    submit, completion = one('resume_submit'), one('entry_completion')
    assert submit['delegate_id'] == main['raw_id'] and submit['delegate_is_state_machine']
    assert not submit['delegate_is_dispatched']
    assert submit['active_coroutine_id'] == resumer['raw_id']
    assert completion['completion_id'] == main['completion_id'] and completion['empty_context']
    assert not graph['diagnostics'] and not graph['active_coroutines'] and not semantic['active_at_exit']
    assert semantic['repair_control'] == spec['repair_control']
    assert semantic['exit_code'] == spec['returncode']
    bases = {row['raw_coroutine_id']: row for row in graph['segments'] if row['capture_reason'] == 'create'}
    assert set(bases) == {main['raw_id'], resumer['raw_id']}
    edges = [edge for edge in graph['edges'] if edge['kind'] == 'coroutine_created_by']
    assert len(edges) == 1 and edges[0]['evidence'] == 'selected-compiler-lambda-copy'
    assert edges[0]['from'] == bases[resumer['raw_id']]['id']
    assert edges[0]['to'] == bases[main['raw_id']]['id']
    samples = [row for row in graph['segments'] if row['capture_reason'] == 'sample']
    raw_samples = [row for row in raw['events'] if row['kind'] == 'sample']
    assert len(samples) == len(raw_samples) == spec['analysis']['attributed_observations']
    for sample, event in zip(samples, raw_samples):
        assert sample['label'] == event['label']
        assert sample['coroutine_id'] == bases[event['raw_id']]['coroutine_id']
        assert sample['frames'] and bases[event['raw_id']]['frames']
    failure = submit['failure_id']
    if spec['mode'] == 'exception':
        assert failure
        thrown = one('state_machine_throw')
        assert thrown['role'] == 'main' and thrown['active_coroutine_id'] == main['raw_id']
        assert thrown['failure_id'] == completion['failure_id'] == failure
        if spec['repair_control']:
            assert spec['returncode'] == 1
            for name in ['entry_scheduled', 'resume_returned', 'entry_async_throw', 'host_uncaught']:
                assert one(name)['failure_id'] == failure
            assert one('host_uncaught')['active_coroutine_id'] is None
            assert not any(name in labels for name in ['resumer_caught', 'resume_threw', 'entry_sync_throw'])
            assert labels.index('resume_returned') < labels.index('host_uncaught')
        else:
            assert spec['returncode'] == 0
            for name in ['entry_sync_throw', 'resume_threw', 'resumer_caught']:
                assert one(name)['failure_id'] == failure
                assert one(name)['active_coroutine_id'] == resumer['raw_id']
            assert not any(name in labels for name in ['host_uncaught', 'entry_scheduled', 'resume_returned'])
    else:
        assert spec['returncode'] == 0 and completion['failure_id'] is None
        assert not any(name in labels for name in ['state_machine_throw', 'resumer_caught', 'entry_scheduled',
                                                 'host_uncaught', 'entry_sync_throw', 'resume_threw'])
        assert one('resume_returned')['failure_id'] == failure
        assert one('resumer_returned')['failure_id'] == failure
        if spec['mode'] == 'handled':
            assert failure and one('main_handled')['failure_id'] == failure
            assert one('main_handled')['active_coroutine_id'] == main['raw_id']
        else:
            assert failure is None and one('main_success')['failure_id'] is None
    if spec['fixture'] == 'original':
        assert spec['stdout'] == ('' if spec['repair_control'] else
                                  'Unexpected exception: Exception: Test exception\n')
    return dict(name=spec['name'], returncode=spec['returncode'],
                failure_id=failure, samples=len(samples), creation_edges=len(edges))


def main():
    execution = read(OUTPUT / 'execution.json')
    assert len(execution['runs']) == 27
    for path, expected in execution['source_sha256'].items():
        assert digest(ROOT / path) == expected, path
    verified = []
    rejected = 0
    for spec in execution['runs']:
        folder = OUTPUT / 'trials' / spec['name']
        if not spec['observed']:
            assert spec['returncode'] == 0
            assert spec['stdout'] == 'Unexpected exception: Exception: Test exception\n'
            continue
        raw, semantic, graph = [read(folder / name) for name in
                                ['events.json', 'semantic.json', 'analysis/graph.json']]
        verified.append(verify_capture(spec, raw, semantic, graph))
        if spec['fixture'] == 'original' and not spec['repair_control']:
            for corruption in ['exception-identity', 'delegate-identity', 'graph-owner']:
                bad_semantic, bad_graph = copy.deepcopy(semantic), copy.deepcopy(graph)
                if corruption == 'graph-owner':
                    sample = next(row for row in bad_graph['segments'] if row.get('label') == 'state_machine_throw')
                    sample['coroutine_id'] = 'unrelated-instance'
                else:
                    name = 'resumer_caught' if corruption == 'exception-identity' else 'resume_submit'
                    observation = next(row for row in bad_semantic['observations'] if row['event'] == name)
                    observation['failure_id' if corruption == 'exception-identity' else 'delegate_id'] = 'unrelated-object'
                try:
                    verify_capture(spec, raw, bad_semantic, bad_graph)
                except AssertionError:
                    rejected += 1
                else:
                    raise AssertionError('Corrupt evidence was accepted: ' + corruption)
    assert len(verified) == 24 and rejected == 9
    result = dict(checked_at=datetime.now(timezone.utc).isoformat(),
                  issue='https://github.com/Kotlin/kotlinx.coroutines/issues/3976',
                  status='historical_node_cause_and_entry_counterfactual_verified',
                  original_plain_runs=3, measured_runs=len(execution['runs']), captures=len(verified),
                  attributed_samples=sum(row['samples'] for row in verified),
                  explicit_lambda_copy_edges=sum(row['creation_edges'] for row in verified),
                  corrupt_evidence_controls_rejected=rejected,
                  scope='Kotlin/JS 1.9.21 IR, kotlinx.coroutines 1.7.3, Node 18.20.8. Explicit generated-code observers and an entry-only scheduling intervention. No source-built compiler repair, browser validation, production overhead, diagnosis speedup or upstream acceptance.',
                  runs=verified, evidence_sha256={})
    for path in sorted((OUTPUT / 'trials').rglob('*')):
        if path.is_file():result['evidence_sha256'][str(path.relative_to(OUTPUT))] = digest(path)
    result['evidence_sha256']['execution.json'] = digest(OUTPUT / 'execution.json')
    (OUTPUT / 'verification.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print('Verified',result['measured_runs'],'runs,',result['captures'],'captures,',
          result['attributed_samples'],'sample joins and',rejected,'corrupt evidence controls')


if __name__ == '__main__':
    main()
