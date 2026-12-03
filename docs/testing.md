# Testing record

`make check` runs everything; CI runs it on every push to `main` and every pull request, and
also builds and smoke-tests the container. No paid model calls.

**Do the tests notice a broken evaluator?** Checked once by hand on 2026-12-02: eight defects
were planted one at a time (missing trace treated as empty, rejected call counted as run, any
root cause accepted, invented evidence allowed, irrelevant evidence accepted, no required checks
passing, a shifted margin boundary, invalid trials ignored). The evaluator and comparison tests
failed for all eight. This is a spot check, not a mutation-testing tool.

CI additionally runs a deliberately worse rule-based agent against a better one and requires
`art compare` to exit non-zero.

Public mode is covered by `tests/test_public.py` and `web/e2e/public.spec.ts`. The browser journey
also runs against a deployed instance:

```bash
cd web && PUBLIC_URL=https://agent-regression-tester.onrender.com npx playwright test --project=public
```

It creates two temporary runs there and counts against the start limit.

## Deployment

The hosted service deploys `main` automatically, and only after the GitHub Actions checks for that
commit pass (Render setting "After CI Checks Pass").
