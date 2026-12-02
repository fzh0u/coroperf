# Test cancellation propagation through composed operations

The composition tests cover normal completion but do not detect a disconnected cancellation source. Add timer-based regressions for cancellation through one composition and through a nested composition. Each case checks terminal, partial and total cancellation, and verifies `operation_aborted` on completion.

The timer never expires. After cancelling the eager parent promise, `timer.cancel()` must find no pending wait: cancellation should already have removed it. That call also cleans up a disconnected wait, so a regression reports a failure and exits instead of hanging. The tests use no signal handlers, network sockets, sleeps or elapsed-time thresholds.

This adds coverage for the connection introduced in [4720832](https://github.com/boostorg/cobalt/commit/4720832d9e4933199096dada5102cbe97a02102d), related to #270. No library implementation changes are included.

Validation on Linux x86-64 with GCC 11.4.0, C++20, standard PMR, develop `028b8605b5ac6e32ad342ac0b9ec0839924f91eb` and Boost 1.90.0 dependency headers:

- All 133 cases in the basic test target pass, including the two new cases. The build uses the target's source list and existing test harness, with header-only Boost.Test in place of the linked test-framework library.
- Reverting only `reset_cancellation_source(handler.get_cancellation_slot())` causes each new case to report three failures, one per cancellation type. Both processes exit normally with Boost.Test status 201.
- The three pre-existing composition cases still pass with that line reverted.

