# Contributing

`make setup`, then `make check` (needs Node 22+ or 20.19+, uv, and Chrome or
`npx playwright install chromium`).

- Keep the scope: running evaluations, comparing versions, investigating failures.
- A change to `evaluator.py`, a dataset or a fixture changes hashes, so old runs are no longer
  comparable. Update `experiments/FROZEN_CASES.sha256` deliberately and say why.
- Add a test that fails without your change.
