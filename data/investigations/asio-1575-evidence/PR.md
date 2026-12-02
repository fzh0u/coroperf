Title: Test per-operation cancellation on closed concurrent channels

The channel close fix in 2da757bb97a7894c9a81505c42c9c0fb2dbb6ac7 added coverage for channel-wide cancellation and draining pending sends. This patch adds two concurrent_channel regression cases for the cancellation-slot path through cancel_by_key after close:

- Cancel one of two pending sends, check channel_cancelled for that send, and receive the other payload successfully.
- Cancel the last pending send, then check that a new receive completes with channel_closed.

Both cases pass on a512954b3f3cbb8c09bf6fe46b5d18f07b3b4815. Reverting only the cancel_by_key send/receive discriminator makes both new cases fail while the three existing concurrent_channel cases pass. Reverting only its closed-state reset makes the second new case fail while the other four cases pass. Cleanup keeps these counterfactual runs bounded without timing assertions or sleeps.

Validation: GCC 11.4.0, C++20, Linux x86-64; all 5 concurrent_channel cases and all 35 unmodified channel cases pass. The patch changes tests only. The runtime repair is Christopher Kohlhoff's existing upstream work.

Related issue: https://github.com/chriskohlhoff/asio/issues/1575

Local contribution commit: 631689fe421cc037dcc795b59cf0250926135bb8

Submission status: prepared locally; no new PR has been submitted or accepted.
