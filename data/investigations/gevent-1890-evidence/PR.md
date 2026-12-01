Restarting a `Timeout` after cancellation reuses a libev timer whose delay has
become the remaining interval. Repeated restarts therefore retain the old
deadline instead of scheduling the full timeout again. Restarting after natural
expiration can likewise raise immediately. This differs from libuv.

Create a fresh timer on restart, preserving the loop, reference flag and
priority, and close the old watcher. The first start keeps its existing path.
Add regressions for cancellation and natural expiration, plus a changelog entry.

Fixes #1890.

Validation on Linux x86-64, CPython 3.13.15, greenlet 3.5.6, using a source build
of master at `08f09eda118b6ee050f93fe645711f5d7051c2ed`:

| Backend | Before | After |
| --- | --- | --- |
| libev-cext | Both new regressions fail | Both pass; 33/34 tests pass |
| libev-cffi | Both new regressions fail | 34/34 tests pass |
| libuv | 34/34 tests pass | 34/34 tests pass |

The four modules were `test__timeout`, `test__api_timeout`, `test__core_timer`
and `test__hub_join_timeout`. The libev-cext failure is the existing low-level
`TestTimerResolution.test_resolution` assertion, which fails before and after
this change. The unchanged program from #1890 prints `Safe` with the patch.

Run the regression modules once per backend:

```sh
for backend in libev-cext libev-cffi libuv; do
  GEVENT_LOOP="$backend" python -m unittest -v \
    gevent.tests.test__timeout \
    gevent.tests.test__api_timeout \
    gevent.tests.test__core_timer \
    gevent.tests.test__hub_join_timeout
done
```
