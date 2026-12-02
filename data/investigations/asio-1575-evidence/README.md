# Asio #1575: closed channels with pending sends

Issue: https://github.com/chriskohlhoff/asio/issues/1575

The reported Boost 1.87 program's close-then-cancel result reproduces on Linux/GCC 11.4: all 50 pending sends finish with error value 0. Applying the five condition changes from Christopher Kohlhoff's existing upstream commit [2da757b](https://github.com/chriskohlhoff/asio/commit/2da757bb97a7894c9a81505c42c9c0fb2dbb6ac7) makes all 50 report channel_cancelled (value 2). The issue's Windows 10/Visual Studio 2022 environment has not been executed.

`Reported.cpp` is the issue's complete code block with newline normalization only. GCC needs standard declarations for thread and chrono; the compiler supplies these with `-include thread -include chrono`. The program keeps 20 workers, 50 sends and the original one-second delay. The standalone current-source comparison changes Boost include paths/namespaces to Asio. All build commands and exact generated sources are retained.

## Mechanism and solution

Boost 1.87 close changes send_state and receive_state to closed while leaving all 50 send operations in waiters_. A subsequent cancel uses `send_state == block` to distinguish pending sends from pending receives. With send_state now closed it routes the send operations through the receive-completion path. The concrete send completion then receives the post action and constructs error value 0. The existing repair preserves receive_state=waiter while sends remain and distinguishes sends with `send_state != waiter`; cancel uses the cancel action and constructs channel_cancelled. It also restores receive_state=closed after cancelling the final queued send.

Close preserves pending sends for later receipt. With no receiver, close alone still leaves join pending on all three source variants during the four-second observation window. A shutdown that intends to abandon pending sends should cancel them using the fixed implementation. Alternatively it can drain pending sends after close. This drain succeeds with the backport and current upstream, while the original Boost 1.87 case remains pending in the observed window.

The existing runtime fix was authored on 2026-07-12 and committed on 2026-07-24. It is already upstream. `existing-upstream-backport.patch` applies its five condition changes to the official Boost 1.87 header. No new library fix is claimed.

## Executed evidence

- 36 ordinary executions: original Boost 1.87, the five-condition backport, and upstream a512954b; close, close-cancel, receive-before-close and receive-after-close; three repetitions per cell. Every run reaches all 50 sends. Pending cases are killed and reaped by their own controller after a four-second window from launch.
- Six final CoroPerf diagnostic executions: three original and three backport. They keep the complete send coroutine body, 20 workers and 50 sends. File gates in main replace the one-second delay: close is released after the observer sees all 50 actual queue insertions, and cancellation is released after the close return observation.
- In every final capture, 50 concrete send operation objects map to 50 distinct send coroutine frames through the queued handler's native awaiter chain. The union of the three handles per operation is exactly the 150 compiler frames observed by CoroPerf. All 150 creations and retirements are retained, with 50 async-init-to-send-body creation edges. The source send body and co_spawn frames were separately created from main; the native awaiting relation is not relabelled as a creation edge.
- Each capture contains 4,900 raw sample snapshots, of which 4,500 are admitted after binding and lifetime checks. Aggregate: 900 compiler-frame lifetimes, 300 creation edges, 27,000 admitted observations out of 29,400 raw snapshots. All 50 creation-parent links per capture use activation intervals after instruction-only creator recovery reaches an external-module boundary; instruction-only recovery identifies no creator links here. Pre-filter instruction/interval sample counters overlap and are not an accepted-sample breakdown. Per-call attribution accuracy was not independently scored.
- Eighteen in-memory corrupt-operation, corrupt-source-frame and corrupt-creator-edge controls are rejected by the evidence verifier. These check consistency of the recorded evidence; they are not an attribution accuracy benchmark.
- Earlier source-checkpoint attempts failed to capture the full queue reliably: three partial captures and one breakpoint probe are retained separately and excluded from all final metrics. Thus the workload execution ledger contains 42 protocol runs plus 4 excluded diagnostic executions, 46 executions total. Unit-test executions are separate.

CoroPerf binary recovery does not consume channel.jsonl. Matching ELF actor/destroy clone symbols select three compiler-frame types from binary-header candidates. Extra version-matched GDB/DWARF observers read the channel queue, typed handler/awaiter chain, close states and completion action/error. Instruction unwinding itself reads no CFI. This case needs debug ELF and explicit resource bridges; general stripped-binary coverage, diagnosis speedup and production overhead have not been measured. The explicit cancel finish breakpoint is not recorded in these captures; the terminal empty-queue observation occurs on destructor cancellation, followed by normal process exit. The report does not treat that observation as the explicit cancel return.

## Test contribution

`concurrent-slot-cancellation-tests.patch` is our separate, test-only contribution against a512954b. Two deterministic cancellation-slot cases cover cancelling one of two sends and cancelling the last send after close. Fixed code passes all 5 concurrent_channel and all 35 channel test cases. Separate one-line reversions of cancel_by_key's discriminator and closed-state reset trigger the expected failures; all existing concurrent_channel cases still pass. `regression-validation.json` and the three test logs preserve these outcomes. This patch is prepared locally at commit 631689fe421cc037dcc795b59cf0250926135bb8; no PR is submitted or accepted.

## Reproduction

Run from the CoroPerf workspace root. GCC 11, GDB with Python, binutils, Python 3 and the dependencies in tools/binaryunwind/requirements.txt are needed.

```sh
python3 research/open-issue-debug/asio-1575/prepare_boost.py
# Check out chriskohlhoff/asio a512954b3f3cbb8c09bf6fe46b5d18f07b3b4815
# at perf-out/open-issue-debug/asio-1575/source/upstream.
# The build scripts use asio/include -> ../include for this repository layout.
python3 research/open-issue-debug/asio-1575/build_cases.py
python3 research/open-issue-debug/asio-1575/run_cases.py
python3 research/open-issue-debug/asio-1575/build_profile.py
python3 research/open-issue-debug/asio-1575/prepare_capture.py --flavor boost187 --out perf-out/open-issue-debug/asio-1575/captures/fresh-original
python3 research/open-issue-debug/asio-1575/run_capture.py --out perf-out/open-issue-debug/asio-1575/captures/fresh-original
python3 research/open-issue-debug/asio-1575/analyze_capture.py --out perf-out/open-issue-debug/asio-1575/captures/fresh-original
```

Use a fresh capture directory per run; repeat with backport187. The published six captures use queue-{boost187,backport187}-{1,2,3}. Apply the test patch to the pinned upstream checkout before running validate_regression.py. verify.py checks the recorded matrix, all six completed captures, dependency provenance, mutations and artifact hashes. export_report.py accepts --site and exports only this issue's row and its own evidence files. The downloadable ZIP retains complete graphs and snapshots, two diagnostic ELFs, build receipts, source dependencies, scripts and licenses. Flat representative JSON files expose one operation per source variant; they are excerpts, with the full graphs in the ZIP.

Boost headers and upstream Asio are distributed under the Boost Software License. Reported.cpp and Profile.cpp retain attribution to the linked issue. This investigation establishes the local Linux mechanism; validation on the reporter's Windows build remains outstanding.
