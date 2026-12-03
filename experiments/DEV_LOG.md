# Development log (development split only; held-out never run before the versions were frozen)

| step | change | development result |
|---|---|---|
| baseline v1, first run | initial prompt | 11/16 |
| harness fix | report parser accepts `\'` (invalid JSON the model emitted); applies to both versions | |
| baseline v1, rerun | same prompt | 12/16 |
| candidate v2, round 1 | added conclusion rules (`dev-v2-round1.txt`) | 12/16 |
| candidate v2, round 2 | added a two-point check before answering | 14/16 (frozen) |

Observed baseline failures that motivated v2: claiming a cause from generic 500 errors, not
retrying a failed tool, and calling a 429 error a dependency timeout.

**Known advantage given to v2:** its rules name the kinds of log message that identify each
mechanism, and the simulator writes exactly those kinds of message. An improvement here shows
the evaluation can detect a prompt change, not that the prompt would help on other telemetry.
Ground-truth ids and held-out cases were never shown to either prompt.
