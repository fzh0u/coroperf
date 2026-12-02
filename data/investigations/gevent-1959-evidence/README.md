# gevent #1959: a wakeup reaches the nested sleep

Issue: https://github.com/gevent/gevent/issues/1959

The reporter already proposed that a yielding finalizer consumes the outer sleep's wakeup. The local work verifies the object sequence in a controlled trigger and supplies a fix with regressions. It also reproduces the unchanged original program on a historical source-rebuilt Waiter. The published wheel did not fail in the new checks, and tracing natural GC did not produce an admissible failure. These are separate results.

## Result and repair

`Waiter.get()` used to register its greenlet before looking up the hub switch method. Lookup can allocate and trigger GC. If a finalizer sleeps on the same greenlet, the outer callback resumes that greenlet while its inner sleep is suspended. The inner sleep returns before its own callback. That callback later finds no receiver and caches its result; the outer waiter still has no saved result and remains blocked.

The patch resolves the bound hub method before publishing the greenlet, then checks for a value or exception delivered during lookup. The outer callback can then store its result while the finalizer is suspended. The inner callback resumes its own sleep, and the outer get consumes its saved result. The existing concurrent-use guard runs before lookup. Explicit `getattr` preserves Python attribute overrides under Cython; the earlier direct inferred-method binding bypassed the trigger and was rejected.

The local contribution is commit `1b2e76740f2429053313f2328f38e8121338c49b`, parent `08f09eda118b6ee050f93fe645711f5d7051c2ed`. It changes `_waiter.py`, adds three tests and includes a changelog. It is prepared locally; no PR has been submitted or accepted.

## Ordinary workload

`Reported.py` matches the issue's first code block after CRLF normalization. It retains the cyclic objects, yielding finalizer, infinite loop, monkey patching and join. Runs use an external three-second observation window from launch; the controller kills and reaps its own still-running process. Continued execution in this window is not a proof that no later failure exists.

- CPython 3.9.15, gevent 22.10.2, greenlet 2.0.2, with only the original Waiter extension rebuilt by Cython 3.0.12: three runs fail with LoopExit after 115–116 printed iterations.
- The same setup with the final Waiter repair: three runs continue, printing over 730,000 iterations each before the external limit.
- The source-baseline control changes only the finalizer's sleep to `pass`; all three runs continue to the same limit.
- The official 22.10.2 wheel in the same interpreter environment also continues in all three new runs. Earlier saved failures and the initial launch checks are retained; they do not make the new wheel checks into failures. GC placement depends on build and launch state.

`ordinary-env39.json` retains the earlier three-way comparison. `ordinary-final.json` records the final repaired binary and no-yield control. The final reported matrix uses the original source-baseline and wheel rows plus these final six runs, twelve executions total.

## CoroPerf evidence

Six reported controlled captures use current source 08f09eda with CPython 3.13.15, greenlet 3.5.6 and Cython 3.2.4. `Trigger.py` forces real collection during hub attribute lookup with one cyclic object whose finalizer calls ordinary `gevent.hub.sleep()`. This is an explicit mechanism test. It is not the unchanged original workload or a measurement of natural-GC frequency.

Three baseline captures use `full-current-baseline-{1,2,3}`. Three final-patch captures use `verified-current-patched-{1,2,3}`. Each has one observed greenlet instance and six diagnostic observations. CoroPerf's ordinary execution-interval recovery assigns four observations to that worker: two native Waiter entries and the independent inner sleep call/return. The two callback snapshots execute on the hub and remain unassigned to the worker. Total: 24 worker-attributed observations out of 36. Creation parentage is unknown; no creator edges or storage retirement are claimed.

GDB reads typed native Waiter fields, callback arguments and matching native stacks using symbols/DWARF. A greenlet switch hook provides interval boundaries. A separate Python profile hook provides sleep checkpoints, and terminal inspection reads waiter ready/value/receiver state and worker completion. Sample events contain no supplied worker ID; the analyzer recovers ownership from the interval journal. This is a diagnostic source/symbol case, not symbol-free native recovery. GDB return tokens do not establish C-frame lifetimes across greenlet switches. These consistency checks do not independently score attribution accuracy, diagnosis speedup or overhead.

In every baseline capture, the outer callback's receiver is the worker, inner sleep returns before its own callback, the inner result is later cached, and the outer waiter remains unready with a receiver. In every repaired capture, the outer callback has no receiver and saves its distinct sentinel value, the inner callback resumes the worker, and the worker finishes. Eighteen corrupt waiter, receiver and graph-owner controls are rejected by the verifier.

Attempts to trace natural GC remain outside these metrics. One source-build attempt received SIGALRM inside a callback before LoopExit, so its failure is confounded. A subsequent attempt without an inferior deadline reached its external 50-second cap without an admissible failure. Early wheel attempts were aborted or interrupted. All are documented in `excluded-captures.json`. Later collector code freezes GC at the workload stop boundary to prevent exception reporting from running additional finalizers. The accepted controlled runs have GC explicitly disabled except for their deliberate collection.

## Regression and reproduction

Both new early-value and early-exception tests fail on the unmodified current Waiter. The concurrent-use guard test passes on both baseline and final repair. On each of libev-cext, libev-cffi and libuv, the final repair passes the focused 14 tests; the existing `test__greenlet` module reports 107 cases with two skips. Combined per backend: 119 passed, two skipped, no failures. Build receipts identify each actual extension, Python and Cython version; the kernel source in the tests equals the committed contribution.

Use the pinned source, dependencies recorded in the build receipts, and the normal project build or `build_waiter.py` to compile the single Waiter extension. The historical runtime reuses other modules from the published 22.10.2 wheel. The current runtime reuses other extensions from a source build of 08f09eda. The baseline and repaired runtime files differ only in the Waiter source/extension; the same new test file is present in both current runtime copies.

```sh
GEVENT_LOOP=libev-cext python -m unittest -v \
  gevent.tests.test__hub.TestWaiter \
  gevent.tests.test__hub.TestWaiterGet \
  gevent.tests.test__hub.TestSleep \
  gevent.tests.test__api_timeout \
  gevent.tests.test__greenlet
```

`run_capture.py` runs a bounded owned GDB process; pass `--python /path/to/version-matched/python` outside this workspace. `analyze_capture.py` passes snapshots and switch events to `bin/coroPerf analyze`. `verify_and_update.py SITE` checks the saved captures, final workload comparison and regressions, then updates only this issue in the supplied site checkout. The published archive contains the final comparison, raw accepted captures, graphs, matching Waiter ELFs and source/collector dependencies. Excluded attempts have explicit receipts and remain in the local case directory.

The gevent code and issue retain their original attribution; gevent and bundled components' licenses are included with distributed artifacts. GitHub issue/PR state needs continued refresh. Upstream PR writing is unavailable in this session, and the authenticated SSH dry run to gevent/gevent was denied without changing that repository.
