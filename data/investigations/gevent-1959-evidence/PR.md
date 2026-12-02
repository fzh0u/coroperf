Preserve waiter wakeups during hub switch method lookup

An outer Waiter may already be registered when lookup of the hub switch
method triggers GC. A yielding finalizer can start a nested sleep on the
same greenlet. The outer callback can then resume the nested sleep, leaving
the outer Waiter without a stored result.

Reject concurrent use before binding the hub switch method. Bind it before
publishing the waiting greenlet. Check for a value or exception delivered
during lookup before deciding to wait.

The two new regressions force collection during lookup and cover an early
value and an early exception. Both fail on master at
08f09eda118b6ee050f93fe645711f5d7051c2ed. A third test verifies the
already-in-use guard. With the patch, 14 tests pass on each of libev-cext,
libev-cffi and libuv.

The existing test__greenlet module also completes 107 cases on each backend
with two skips and no failures (119 passed and two skipped per backend
including the focused modules). The original program
on CPython 3.9.15, gevent 22.10.2 and greenlet 2.0.2 reproduces LoopExit in
three runs when only the unmodified Waiter extension is rebuilt with Cython
3.0.12. Rebuilding that extension with this fix keeps the unchanged program
advancing in all three runs through an external three-second observation
window. The published wheel does not fail in this check; this is a
source-build reproduction, not a reproduction of that wheel.

Explicit getattr preserves Python hub attribute overrides when Cython infers
the hub type. A direct inferred-method binding was rejected because it
bypassed the controlled lookup and failed the collection assertion.

Local commit: 1b2e76740f2429053313f2328f38e8121338c49b.
Submission status: prepared; no upstream PR has been created or accepted.

Addresses #1959.
