"""Add explicit, checked observers to a selected Kotlin 1.9.21 JS output."""
import argparse
from pathlib import Path
import re


def inject(bundle):
    observer = Path(__file__).with_name('observer.js').read_text(encoding='utf-8')
    for constructor, role in [('$mainCOROUTINE$0', 'main'), ('main$slambda', 'resumer')]:
        pattern = (r'(  function ' + re.escape(constructor) +
                   r'\([^)]*\) \{\n(?:    this\.[^\n]*;\n)*'
                   r'    CoroutineImpl.call\(this, resultContinuation\);)')
        bundle, count = re.subn(pattern, lambda m: m[1] +
                               f"\n    __coroKotlinProbe.created(this, '{role}', resultContinuation);", bundle)
        if count != 1:
            raise ValueError(f'Expected one constructor for {constructor}, found {count}')
    marker = '  main(get_EmptyContinuation());'
    if bundle.count(marker) != 1:
        raise ValueError('Expected one compiler-generated main invocation')
    # Original-fixture catch observation; the controlled fixture uses the
    # explicit coroPerfKotlinEvent callback instead.
    catch = '              var unexpected = this.exception_1;'
    if bundle.count(catch) == 1:
        bundle = bundle.replace(catch, catch +
                                "\n              __coroKotlinProbe.record('resumer_caught', unexpected, {});")
    return bundle.replace(marker, observer + '\n' + marker)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    args.output.write_text(inject(args.input.read_text(encoding='utf-8')), encoding='utf-8')


if __name__ == '__main__':
    main()
