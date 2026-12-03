# Architecture

```mermaid
flowchart LR
  E[Engineer] --> UI[React interface]
  E --> CLI[art CLI]
  UI -->|/api/v1| API[FastAPI]
  API --> R[Runner: one active run]
  CLI --> R
  R --> A[Agent adapter]
  A --> M[Model with native tool calling]
  A --> T[Registered read-only tools]
  R --> V[Evaluator: deterministic checks]
  V -->|check results| R
  R -->|saves each trial| DB[(SQLite, through storage.py)]
  DB --> C[Comparison and failure views]
```

| Module | Responsibility |
|---|---|
| `models.py` | Pydantic contracts |
| `evaluator.py` | Checks and trial status; no I/O |
| `runner.py` | Lifecycle, limits, cancellation, manifests |
| `comparison.py` | Summaries, case bootstrap, verdict rules |
| `storage.py` | SQLite, migrations, restart policy, backup |
| `security.py` | Redaction before persistence |
| `service.py` | Operations shared by CLI and API |
| `api/app.py` | HTTP, access control, static hosting |
| `public.py` | Public mode: allowlist, rate limits, temporary visitor storage |
| `examples/incident_agent/` | Reference agent, tools, simulator, datasets |

## Decisions

- **SQLite**: one operator, small data, no extra service. WAL mode, one connection behind a lock.
- **One run at a time**, in a thread: no queue to operate.
- **Restart policy**: pending or running runs become `interrupted`; finished trials stay.
  A retry is a new run.
- **Backup**: `Storage.backup(path)` uses SQLite's online backup; restore by pointing
  `ART_DB` at the copy.
- **No agent framework**: the tool loop is about 80 lines (`examples/incident_agent/agent.py`).
