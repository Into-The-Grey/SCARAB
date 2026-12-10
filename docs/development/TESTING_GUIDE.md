# Testing guide

Run the complete local quality gate with:

```sh
./scripts/check.sh
```

The script runs Ruff lint, Ruff format verification, and pytest using
`QT_QPA_PLATFORM=offscreen`. Tests initialize their own temporary file-backed SQLite
databases, exercise migrations and idempotent category/risk seeding, and use pytest-qt for
navigation, library organization, source editing, revision history, and research separation.
Chronicle tests also cover the v0.3 additive migration, snapshot provenance, checksum
immutability, restore restrictions, comparison edge cases, integrity reports, audit filters,
pagination, and sanitized export.

The repository performance exercise seeds synthetic benign records in a disposable database
at 100, 1,000, and 10,000 rows. It measures initialization, main-window construction, FTS
search, opening/saving, list-query/model population, and theme switching. The reproducible
measurement procedure and host-specific results are recorded in the
[0.2.0 implementation report](MILESTONE_0.2_IMPLEMENTATION_REPORT.md).
The Chronicle-specific results and measured history/audit workloads are recorded in the
[0.3.0 implementation report](MILESTONE_0.3_IMPLEMENTATION_REPORT.md).

No test connects to hardware or modifies a user's application database. The CI workflow
runs the same checks on macOS, Windows, and Linux; only the current host's result should be
claimed as locally verified.
