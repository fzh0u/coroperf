"""Run Timeout and timer regression modules against a pinned source build."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--checkout', required=True, type=Path)
    parser.add_argument('--python', required=True, type=Path)
    parser.add_argument('--variant', required=True, choices=['baseline', 'patched'])
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    checkout, interpreter, output = args.checkout.resolve(), args.python.absolute(), args.out.resolve()
    output.mkdir(parents=True, exist_ok=True)
    revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=checkout, text=True).strip()
    paths = ['src/gevent/timeout.py', 'src/gevent/tests/test__timeout.py']
    hashes = {p: hashlib.sha256((checkout / p).read_bytes()).hexdigest() for p in paths}
    receipt = dict(checked_at=datetime.now(timezone.utc).isoformat(), revision=revision,
                   variant=args.variant, source_sha256=hashes, runs=[])
    for backend in ['libev-cext', 'libev-cffi', 'libuv']:
        env = os.environ.copy()
        env['GEVENT_LOOP'] = backend
        command = [str(interpreter), '-m', 'unittest', '-v',
                   'gevent.tests.test__timeout', 'gevent.tests.test__api_timeout',
                   'gevent.tests.test__core_timer', 'gevent.tests.test__hub_join_timeout']
        result = subprocess.run(command, cwd=checkout, env=env, capture_output=True,
                                encoding='utf-8', timeout=120)
        log = result.stdout + result.stderr
        filename = f'{args.variant}-{backend}.log'
        (output / filename).write_text(log, encoding='utf-8')
        counts = re.findall(r'Ran (\d+) tests?', log)
        row = dict(backend=backend, command=command, returncode=result.returncode,
                   tests=int(counts[-1]) if counts else None,
                   failures=re.findall(r'^(?:FAIL|ERROR): (.+)$', log, re.MULTILINE),
                   log=filename, log_sha256=hashlib.sha256(log.encode('utf-8')).hexdigest())
        receipt['runs'].append(row)
        print(json.dumps(row), flush=True)
    (output / f'{args.variant}.json').write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
