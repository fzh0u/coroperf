"""Compile the original program with an explicit asynchronous main completion."""
from datetime import datetime, timezone
import difflib
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[3]
SOURCE = Path(__file__).resolve().parent
OUTPUT = ROOT / 'perf-out/open-issue-debug/kotlin-3976'
ORIGINAL = ROOT / 'ccfa-workfiles/reviews/open-issues-20261201-continuation/runs/kotlinx.coroutines-3976'
NODE = ROOT / '.toolchains/node/node-v18.20.8-linux-x64/bin/node'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    original = (ORIGINAL / 'Repro.kt').read_text(encoding='utf-8')
    assert original.count('suspend fun main() {') == 1
    updated = original.replace('suspend fun main() {', 'suspend fun runMain() {')
    updated = updated.replace('import kotlin.coroutines.resumeWithException',
                              'import kotlin.coroutines.resumeWithException\nimport kotlin.coroutines.startCoroutine')
    updated += '''
// Node/browser application workaround; not a compiler or library repair.
private external fun setTimeout(callback: () -> Unit, delay: Int): dynamic

fun main() {
    val body: suspend () -> Unit = { runMain() }
    body.startCoroutine(object : Continuation<Unit> {
        override val context = EmptyCoroutineContext
        override fun resumeWith(result: Result<Unit>) {
            result.exceptionOrNull()?.let { failure ->
                setTimeout({ throw failure }, 0)
            }
        }
    })
}
'''
    program = SOURCE / 'Workaround.kt'
    program.write_text(updated, encoding='utf-8')
    patch = ''.join(difflib.unified_diff(original.splitlines(keepends=True),updated.splitlines(keepends=True),
                                       fromfile='a/Repro.kt',tofile='b/Repro.kt'))
    (SOURCE / 'application-workaround.patch').write_text(patch,encoding='utf-8')
    destination = OUTPUT / 'application-workaround'
    destination.mkdir()
    command = json.loads((OUTPUT / 'build/controlled-build.json').read_text(encoding='utf-8'))['command']
    command[command.index('-ir-output-dir')+1]=str(destination)
    command[command.index('-ir-output-name')+1]='workaround'
    command[-1]=str(program)
    env=os.environ.copy();env['JAVA_HOME']=str((ROOT/'.tools/affected-jdk21/jdk-21.0.1+12').resolve())
    compiled=subprocess.run(command,env=env,capture_output=True,encoding='utf-8',timeout=120)
    (destination/'build.log').write_text(compiled.stdout+compiled.stderr,encoding='utf-8')
    compiled.check_returncode()
    runs=[]
    for repeat in range(1,4):
        result=subprocess.run([str(NODE),str(destination/'workaround.js')],capture_output=True,encoding='utf-8',timeout=10)
        stdout,stderr=destination/f'run-{repeat}.stdout.log',destination/f'run-{repeat}.stderr.log'
        stdout.write_text(result.stdout,encoding='utf-8');stderr.write_text(result.stderr,encoding='utf-8')
        assert result.returncode==1 and not result.stdout
        assert 'Exception: Test exception' in result.stderr and 'Unexpected exception:' not in result.stderr
        runs.append(dict(repeat=repeat,returncode=result.returncode,stdout=stdout.name,stderr=stderr.name))
    record=dict(checked_at=datetime.now(timezone.utc).isoformat(),command=command,
                source_path=str(program.relative_to(ROOT)),source_sha256=digest(program),runs=runs,
                scope='Source-compiled Node application entry workaround. No compiler/library source repair or browser execution.',
                sha256={str(p.relative_to(destination)):digest(p) for p in destination.rglob('*') if p.is_file()})
    (destination/'verification.json').write_text(json.dumps(record,indent=2)+'\n',encoding='utf-8')
    print('Source-built application workaround: 3/3 host-reported failures, no resumer catch, exit 1')


if __name__=='__main__':
    main()
