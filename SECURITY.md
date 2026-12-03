# Security

Single-operator tool. Report problems through a private GitHub security advisory.

- Binds to loopback by default. There, requests with a foreign `Host` or `Origin` are refused.
- With `ART_OPERATOR_TOKEN`, starting and cancelling runs need a bearer header (not a cookie,
  so other sites cannot send it for you). Reads stay open: do not put private data in a
  public instance. Without a token on a non-loopback host the instance is read-only.
- No TLS and no rate limiting of its own: put it behind a host that terminates HTTPS.
  Inference is bounded by one active run, 300 trials per run and per-trial limits.
- Provider keys are read from the environment, never stored or sent to the browser.
- Stored trials pass through pattern-based redaction. It will not catch every secret.
- Tool output is untrusted data: only registered read-only tools can run, model output is
  never executed, and React escapes everything it renders.
- No code, commands or agent URLs can be submitted through the API.
