# Security

Single-operator tool. Report problems through a private GitHub security advisory.

- Binds to loopback by default. There, requests with a foreign `Host` or `Origin` are refused.
- With `ART_OPERATOR_TOKEN`, starting and cancelling runs need a bearer header (not a cookie,
  so other sites cannot send it for you). Reads stay open: do not put private data in a
  public instance. Without a token on a non-loopback host the instance is read-only.
- No TLS of its own: put it behind a host that terminates HTTPS. Operator and local modes
  have no rate limiting; inference is bounded by one active run, 300 trials per run and
  per-trial limits.
- Provider keys are read from the environment, never stored or sent to the browser.
- Stored trials pass through pattern-based redaction. It will not catch every secret.
- Tool output is untrusted data: only registered read-only tools can run, model output is
  never executed, and React escapes everything it renders.
- No code, commands or agent URLs can be submitted through the API.

## Public mode (`ART_PUBLIC_SCRIPTED=1`)

Used by the hosted site. Anonymous visitors may start the two rule-based agents on
`incident-dev` or `incident-smoke`, 1 to 3 trials. No language model is reachable and runs
cannot be cancelled. An operator token turns this mode off.

| Limit | Value |
|---|---|
| Starts | 10 per client and 60 in total per 10 minutes |
| API reads | 240 per client and 1500 in total per minute |
| Comparisons and exports | additionally 60 per client and 300 in total per minute |
| Evaluations at once | 1; others wait up to 10 s, then get 429 |
| Visitor runs kept | 40, each for at most an hour, in a separate temporary database |

`ART_CLIENT_IP_HEADER` names the header holding the visitor's address. Set it only to a header
your proxy **overwrites** (the hosted site uses `CF-Connecting-IP`). Without it, or if the value
is not a single address, the connection's address is used, so behind a proxy everyone shares one
bucket.

What these limits do not do:

- Someone who can reach the server without passing the proxy could forge that header and evade
  the per-client limits. The totals still apply.
- One abuser can use up a total and lock other visitors out for the rest of the window.
- Counters are held in memory and reset on restart. This is not denial-of-service protection.
- Visitor runs are visible to all visitors.
