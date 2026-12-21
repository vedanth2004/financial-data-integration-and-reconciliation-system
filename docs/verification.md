# Actual execution evidence

Verified locally on 2026-12-21 with Python 3.13.17 on Windows, Docker Desktop,
the mock API in a Linux container, and MySQL Community Server 8.0.44 in Docker.
These are measured functional results, not performance or production claims.

## Completed checks

- Installed requirements in a clean Python virtual environment.
- Generated the default seed-42 dataset: 5,000 base composite invoice keys,
  5,000 internal rows partitioned between CSV and XML, and 5,000 external JSON rows.
- Built the API Docker image and started MySQL and API services.
- Tested fresh schema initialization in a separate Compose project with its own
  empty MySQL volume and host port 3308. Ran the full pipeline against that database.
- Called the API health endpoint: `status=ok`, `simulated=true`, `records=5000`.
- Extracted CSV and XML and all ten 500-row JSON API pages.
- Loaded 10,000 staging rows, 4,900 clean internal rows, 4,750 clean external rows,
  and 350 validation error rows (including duplicate error entries).
- Executed the actual MySQL reconciliation SQL and all analysis report queries.
- Repeated native execution and ran the Docker pipeline service. Unchanged
  inputs reused the completed snapshot without creating duplicate invoice data.
- Exported all reports and downloaded `reconciliation_report.csv` over HTTP (200).
- Verified failed-load rollback and persisted FAILED audit status using a
  deliberately injected exception after loading.
- Ran `RUN_INTEGRATION=1 python -m pytest -q`: **31 passed**, one upstream
  Starlette/AnyIO deprecation warning. No skipped integration tests in this run.
- Ran the same full suite inside the Linux pipeline container: **31 passed**,
  the same upstream deprecation warning, and process exit code 0. Both MySQL
  and the API remained healthy after this check.

The main completed run was `c60b9e00-3b06-4113-aabd-e43e94e3e1a2`. The separate
fresh-install check produced `2f36872e-8437-41bb-814e-1586f2496697`. IDs and
timestamps naturally differ in other executions. The test suite may leave a
FAILED audit record from its intentional rollback test; that is expected.

## SQL result counts

| Category | Logical invoice keys | Percentage |
| --- | ---: | ---: |
| MATCHED | 4550 | 91.00 |
| MULTIPLE_FIELD_MISMATCH | 100 | 2.00 |
| MISSING_IN_INTERNAL | 50 | 1.00 |
| MISSING_IN_EXTERNAL | 50 | 1.00 |
| DUPLICATE_INVOICE | 100 | 2.00 |
| INVALID_RECORD | 150 | 3.00 |
| Total | 5000 | 100.00 |

There are 450 nonmatched keys: 100 monetary mismatches, 100 missing keys,
100 duplicate keys and 150 invalid keys. The 100 duplicate source groups contain
200 rows, including 100 excess copies. All copies remain in staging.

Single-component mismatch categories have zero occurrences in this generated
dataset. Their SQL branches were independently exercised using read-only fixture
CTEs; enforcing purchase + tax = total makes isolated monetary changes invalid
in normal ingestion.

Comparable INR pairs produced signed purchase differences of **-500.00**, tax
differences of **+250.00**, and total differences of **-250.00**. The sum of
absolute total differences was **250.00**. Differences are internal minus
external. These sums exclude missing/quarantined/uncomparable pairs, whose
differences are NULL. They are not estimates of all missing financial exposure.

## Reproduce

Follow the README setup, then run:

```bash
python -m scripts.generate_data
docker compose up -d --build --wait
python main.py --init-db
python main.py
RUN_INTEGRATION=1 python -m pytest -q
docker compose --profile tools run --rm pipeline
docker compose --profile tools run --rm -e RUN_INTEGRATION=1 pipeline python -m pytest -q
curl --fail http://localhost:8000/health
curl --fail -o reconciliation_report.csv http://localhost:8000/api/reports/reconciliation_report.csv
```

Generated data, runtime logs and reports are intentionally ignored by Git. This
document preserves a compact measured result for reviewers. No GitHub remote was
configured and no push was performed.
