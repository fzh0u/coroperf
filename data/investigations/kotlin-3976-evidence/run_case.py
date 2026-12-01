"""Run the original Kotlin/JS incident and matched entry-completion controls."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess

from instrument import inject


ROOT = Path(__file__).resolve().parents[3]
SOURCE = Path(__file__).resolve().parent
OUTPUT = ROOT / 'perf-out/open-issue-debug/kotlin-3976'
ORIGINAL = ROOT / 'ccfa-workfiles/reviews/open-issues-20261201-continuation/runs/kotlinx.coroutines-3976'
NODE = ROOT / '.toolchains/node/node-v18.20.8-linux-x64/bin/node'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    original = ORIGINAL / 'js/repro.js'
    controlled = OUTPUT / 'build/controlled/regression.js'
    assert digest(original) == 'bb67717e1f51318f9a066e657cdd8570b8d52fd2910bd7c49aae290ab7e8c26d'
    files = [original, ORIGINAL / 'Repro.kt', controlled, SOURCE / 'Regression.kt',
             SOURCE / 'observer.js', SOURCE / 'instrument.py',
             ORIGINAL / 'deps/kotlinc/lib/kotlin-compiler.jar',
             ORIGINAL / 'deps/kotlinc/lib/kotlin-stdlib-js.jar',
             ORIGINAL / 'deps/coroutines-1.7.3.klib', ORIGINAL / 'deps/atomicfu-js.klib',
             ORIGINAL / 'deps/atomicfu-runtime.klib', ORIGINAL / 'deps/dom.klib',
             ROOT / 'core/evidence.mjs', NODE]
    receipt = dict(started_at=datetime.now(timezone.utc).isoformat(), runs=[],
                   source_sha256={str(p.relative_to(ROOT)): digest(p) for p in files},
                   node_version=subprocess.check_output([str(NODE), '--version'], text=True).strip(),
                   controlled_build=json.loads((OUTPUT / 'build/controlled-build.json').read_text(encoding='utf-8')))
    generated = {}
    for label, bundle in [('original', original), ('controlled', controlled)]:
        target = OUTPUT / 'build' / (label + '-observed.js')
        target.write_text(inject(bundle.read_text(encoding='utf-8')), encoding='utf-8')
        generated[label] = target
        receipt['source_sha256'][str(target.relative_to(ROOT))] = digest(target)
    specifications = [('original', 'exception', False, False)]
    specifications += [('original', 'exception', True, repair) for repair in [False, True]]
    specifications += [('controlled', mode, True, repair)
                       for mode in ['exception', 'handled', 'success'] for repair in [False, True]]
    trials = OUTPUT / 'trials'
    trials.mkdir(exist_ok=True)
    for fixture, mode, observed, repair in specifications:
        for repeat in range(1, 4):
            name = f'{fixture}-{mode}-' + ('entry-control' if repair else 'baseline')
            name += ('-observed' if observed else '-plain') + f'-{repeat}'
            destination = trials / name
            # Do not overwrite prior measurements on an accidental rerun.
            destination.mkdir()
            command = [str(NODE), str(generated[fixture] if observed else original)]
            env = os.environ.copy()
            env.update(KOTLIN_ENTRY_CASE=mode, KOTLIN_ENTRY_REPAIR='1' if repair else '0',
                       COROPERF_KOTLIN_OUT=str(destination))
            result = subprocess.run(command, env=env, capture_output=True, encoding='utf-8', timeout=10)
            (destination / 'stdout.log').write_text(result.stdout, encoding='utf-8')
            (destination / 'stderr.log').write_text(result.stderr, encoding='utf-8')
            row = dict(name=name, fixture=fixture, mode=mode, observed=observed,
                       repair_control=repair, repeat=repeat, returncode=result.returncode,
                       stdout=result.stdout, command=command, environment={k: env[k] for k in
                         ['KOTLIN_ENTRY_CASE', 'KOTLIN_ENTRY_REPAIR', 'COROPERF_KOTLIN_OUT']})
            if observed:
                analysis_command = [str(ROOT / 'bin/coroPerf'), 'analyze', '--input',
                                    str(destination / 'events.json'), '--out-dir', str(destination / 'analysis')]
                analysis = subprocess.run(analysis_command, capture_output=True, encoding='utf-8', timeout=20)
                (destination / 'analysis.log').write_text(analysis.stdout + analysis.stderr, encoding='utf-8')
                analysis.check_returncode()
                row['analysis'] = json.loads(analysis.stdout)
            receipt['runs'].append(row)
            print(name, 'exit', result.returncode, flush=True)
    receipt['finished_at'] = datetime.now(timezone.utc).isoformat()
    (OUTPUT / 'execution.json').write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
