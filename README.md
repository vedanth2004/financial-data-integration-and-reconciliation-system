# Financial Data Integration and Reconciliation System

A SQL-focused portfolio project that integrates invoices from CSV, XML and a
paginated REST API, validates them in Python, and reconciles internal and external
snapshots in MySQL 8. This is an independent demonstration using synthetic data
and a simulated external API, not a production tax compliance system.

## Problem and architecture

Invoice formats and invoice numbers differ between systems. Missing records,
duplicates and incorrect amounts prevent reliable comparison. This project
standardizes both snapshots, retains rejected source records, and uses SQL to
explain differences by composite invoice key.

```mermaid
flowchart LR
    CSV[Internal CSV] --> E[Python extraction]
    XML[Internal XML] --> E
    JSON[Synthetic JSON] --> API[Mock FastAPI service]
    API -->|Requests pagination| E
    E --> T[Pandas mapping and Decimal validation]
    T --> S[(MySQL staging and validation errors)]
    T --> C[(Clean internal and external invoices)]
    S --> Q[SQL CTEs and reconciliation]
    C --> Q
    Q --> R[CSV reports and terminal summary]
```

Stack: Python 3.13, Pandas, Requests, FastAPI, MySQL 8.0.16+, SQL,
Pytest, Docker Compose and GitHub Actions. Dependencies are pinned in
`requirements.txt`. The Compose database image is MySQL 8.0.44.

## Quick start: Linux or Windows WSL

Install Python 3.13, Git, Docker with Compose, and start the Docker engine.
Run these commands from this repository's root:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python -m scripts.generate_data
docker compose up -d --build --wait
python main.py --init-db
python main.py
python -m pytest -q
RUN_INTEGRATION=1 python -m pytest -q
```

The second pipeline invocation demonstrates unchanged-snapshot reuse. The first
test command runs offline unit tests and explicitly skips service-dependent tests.
The second includes real MySQL/API integration tests. Integration assertions use
the default 5,000-key, seed-42 dataset: regenerate defaults before running them.

Native PowerShell is also supported:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python -m scripts.generate_data
docker compose up -d --build --wait
python main.py --init-db
$env:RUN_INTEGRATION = '1'
python -m pytest -q
```

If PowerShell script activation is restricted, call
`.\.venv\Scripts\python.exe` directly. The `.env` example contains local-only
demo passwords. Set your own values before using a shared environment. Never
commit `.env`. Ports bind to loopback. Host MySQL port defaults to 3307 to avoid
conflicting with existing local databases; API port is 8000.

To run the pipeline itself in Docker after generating data:

```bash
docker compose --profile tools run --rm pipeline
```

To run the API outside Docker, start only `docker compose up -d mysql` and run
`uvicorn api.main:app --host 127.0.0.1 --port 8000` in another terminal. The API
loads its JSON snapshot on startup: restart it after regenerating data.
`docker compose down` stops services and preserves the MySQL volume. Credentials
and schema initialization in the MySQL image apply on the first volume creation;
changing `.env` does not update existing database users. `--init-db` creates missing
tables; it is not a schema migration tool.

## Repository

```text
.
├── api/main.py                  # simulated API and report downloads
├── pipeline/
│   ├── extract.py               # CSV, safe XML, paginated Requests JSON
│   ├── transform.py             # schema mapping, dates, money, duplicates
│   ├── load.py                  # batch inserts and SQL reconciliation
│   └── report.py                # SQL metrics and CSV exports
├── sql/
│   ├── schema.sql
│   ├── reconciliation.sql
│   └── analysis_queries.sql
├── scripts/generate_data.py
├── tests/                      # unit tests and opt-in real MySQL tests
├── docs/interview-guide.md      # explanation, 10 questions, 4 resume bullets
├── docs/verification.md         # actual local verification results
├── data/                       # generated inputs (ignored)
├── reports/                    # generated outputs (ignored)
├── .github/workflows/tests.yml
├── config.py
├── main.py
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
├── .env.example
├── .gitignore
└── LICENSE
```

## Data and ETL

`python -m scripts.generate_data --count 5000 --seed 42` creates 5,000 base
composite invoice keys. Internal CSV and XML are **nonoverlapping partitions** of
one internal snapshot. JSON contains the external snapshot served by FastAPI.
Each invoice contains invoice and vendor identifiers, vendor name, invoice date,
purchase, tax, total and currency. Invoice numbers repeat across vendors on purpose.

The generator introduces exact and conflicting duplicates, source omissions,
incorrect tax/total values, missing fields, invalid monetary strings, inconsistent
headers, whitespace and three explicit date formats. Generation uses a local
fixed-seed random generator and deterministic dates. `data/manifest.json` records
the seed, base key count and source row counts.

Extraction keeps CSV values as strings, safely parses XML with defusedxml, and
uses Requests GET pagination with timeouts and three retries on transient errors.
Page validation rejects truncated responses and changing total counts. Dates
accept ISO, day/month/year and year/month/day; ambiguous US month/day format is
not inferred. Identifiers are trimmed and uppercased. All eight fields are
mandatory. Monetary values must be finite, nonnegative, at most two nonzero
decimal places and within DECIMAL(14,2). No float equality or silent rounding is
used. Total must equal purchase plus tax exactly.

All rows retain the original JSON payload and file/API row provenance in staging.
Duplicate detection spans both internal file partitions and includes invalid
copies. Every duplicate copy is quarantined; clean tables contain only valid,
unique source keys. Validation errors include duplicates and failed field checks.

Batch parameterized inserts load source rows, validation errors and clean tables.
Reconciliation runs in the same transaction. A failure rolls back the snapshot
and persists FAILED run status. A content fingerprint identifies an unchanged
snapshot; repeat runs reuse it and regenerate reports. A MySQL advisory lock
serializes writers. Changed inputs create a new auditable run instead of mixing
old and new source data. Bump the contract version in `main.py` after changing
transformation or reconciliation semantics.

## Database schema

```mermaid
erDiagram
    pipeline_runs ||--o{ staging_invoices : captures
    staging_invoices ||--o{ validation_errors : rejects
    pipeline_runs ||--o{ internal_invoices : scopes
    pipeline_runs ||--o{ external_invoices : scopes
    pipeline_runs ||--o{ reconciliation_results : produces
    vendors ||--o{ internal_invoices : supplies
    vendors ||--o{ external_invoices : supplies
```

Clean tables have composite primary keys `(run_id, vendor_id, invoice_id)`, vendor
and run foreign keys, DECIMAL columns and arithmetic CHECK constraints. Staging
permits invalid/unkeyed records, retains raw payloads, and uniquely identifies
each source row within a run. Reconciliation results have one unique result per
run/key; unkeyed invalid rows receive separate `ROW:<staging_id>` identifiers.
Indexes support key joins and category/vendor/date reporting. The vendor table
stores the latest observed display name, while raw snapshots retain source names.

## SQL reconciliation methodology

`sql/reconciliation.sql` is the comparison engine. Python does not compare invoice
amounts across sources.

1. `keyed` groups staged records by composite key. `issues` identifies any key
   having invalid fields or duplicate source rows.
2. `pairs` uses a LEFT JOIN plus a reverse anti-join with UNION ALL to emulate a
   full outer comparison in MySQL. Composite keys prevent cross-vendor matches.
3. `clean` uses a NOT EXISTS subquery to exclude quarantined keys from comparison.
   This prevents invalid counterparts from being mislabeled as missing records.
4. CASE expressions classify duplicates, invalid records, missing source records,
   exact matches and monetary discrepancies. Priority is duplicate, invalid,
   missing, then comparison. A key can have both duplicate and validation issues;
   all underlying errors remain available even though it has one primary category.

Supported categories are `MATCHED`, `PURCHASE_AMOUNT_MISMATCH`,
`TAX_AMOUNT_MISMATCH`, `TOTAL_AMOUNT_MISMATCH`, `MULTIPLE_FIELD_MISMATCH`,
`MISSING_IN_INTERNAL`, `MISSING_IN_EXTERNAL`, `DUPLICATE_INVOICE`, `INVALID_RECORD`.
Currency and invoice-date conflicts are classified as multiple-field mismatches
with an explanatory detail. Differences are **internal minus external**. Currency
conflicts suppress monetary differences; no exchange rates are assumed.

Strict arithmetic validation means a valid change to one monetary component
usually changes another, resulting in MULTIPLE_FIELD_MISMATCH. A lone incorrect
total is INVALID_RECORD. The isolated single-field SQL branches are retained and
tested with read-only SQL fixture CTEs in a rolled-back connection; physical
tables and normal ETL always enforce CHECKs and validation.

`sql/analysis_queries.sql` demonstrates GROUP BY, HAVING, INNER JOIN, aggregates,
window percentages and DENSE_RANK. It reports category counts/percentages, vendor
discrepancies, monthly results, duplicate source groups and extracted-row metrics.
Financial sums are grouped by currency. Missing/invalid/duplicate keys have NULL
monetary differences because no defensible comparable pair exists. Monthly
quarantine results use the earliest available valid date; unparseable dates are NULL.
The CTE placement follows the [MySQL INSERT/WITH syntax](https://dev.mysql.com/doc/refman/8.0/en/with.html).

## API

This is a simulated external financial service with synthetic data only. OpenAPI
documentation: <http://localhost:8000/docs>.

| Endpoint | Behavior |
| --- | --- |
| `GET /health` | Status, simulation marker, loaded source row count |
| `GET /api/invoices?page=1&page_size=500` | `items`, `page`, `page_size`, `total`; maximum page size 1000 |
| `GET /api/invoices/INV-00000?vendor_id=VEN-000` | All copies of this composite key, or 404; vendor ID required |
| `GET /api/reports/reconciliation_report.csv` | Download a generated report, or 404 before pipeline execution |

Report downloads are a local demo convenience. The API allows only known report
filenames. It does not accept arbitrary file paths. Pagination is stable while
the service is running because the synthetic snapshot is loaded at startup.

## Reports and metrics

`reports/` contains `reconciliation_report.csv`, `mismatch_report.csv`,
`validation_errors.csv`, `vendor_summary.csv`, `reconciliation_summary.csv`, plus
`monthly_summary.csv`, `duplicate_groups.csv`, `run_metrics.csv`,
`discrepancy_ranking.csv` and `execution_summary.json`. The mismatch report
contains every nonmatched category, including missing and rejected records.
The five primary CSVs and monthly summary are downloadable through the API.
Logs are written to `logs/pipeline.log` and the terminal.

Extracted rows, logical invoice keys, invalid source rows, duplicate groups and
excess duplicate copies are different measures. Category percentages use result
keys as the denominator; matched percentage is not a claimed accuracy score.
No performance or reconciliation statistics are hardcoded in report generation.
See [actual execution evidence](docs/verification.md) for measured results.

Actual default-dataset execution on MySQL 8.0.44:

| Category | Invoice keys | Percentage |
| --- | ---: | ---: |
| MATCHED | 4,550 | 91% |
| MULTIPLE_FIELD_MISMATCH | 100 | 2% |
| MISSING_IN_INTERNAL | 50 | 1% |
| MISSING_IN_EXTERNAL | 50 | 1% |
| DUPLICATE_INVOICE | 100 | 2% |
| INVALID_RECORD | 150 | 3% |

There were 10,000 extracted source rows, 150 invalid source rows and 100 duplicate
groups containing 200 source rows (100 excess copies). Repeating execution reused
the completed run. All 31 automated tests passed on Windows and inside the Linux
container, including real MySQL integration tests; one upstream Starlette/AnyIO
deprecation warning was emitted per test run.

## Testing and limitations

Tests cover reproducible generation, CSV/XML/JSON parsing, schema normalization,
invalid money and required fields, conflicting duplicates, API endpoints and
failures. Integration tests run the actual MySQL SQL and verify every classifier,
missing records, quarantine precedence, CSV output and unchanged-run reuse.
GitHub Actions runs the services and both test groups on Linux.

This is a local batch demonstration: no authentication, real tax rules, credit
notes, currency conversion, schema migrations, scheduling or incremental CDC.
Snapshots are small enough to fit in memory. Content fingerprints are order
sensitive. A completed run with a report-export failure can regenerate its files
on retry. Report files represent the latest requested export and are not an
immutable per-run archive. Pre-extraction failures are logged before a run can
be fingerprinted. A process killed before status update can leave RUNNING audit
rows; normal exceptions become FAILED. No production availability claims are made.

Future work: immutable snapshot tokens, per-run report directories, operational
metrics, migrations, authentication, vendor history and incremental loading.

## Interview and GitHub publication

See [the interview guide](docs/interview-guide.md) for a simple explanation,
ten technical questions and four resume bullets based on implemented features.

Create an empty repository on GitHub, then run these commands locally after
reviewing the files. No remote push is performed by project setup.

```bash
git init -b main
git add .
git status                 # verify .env, generated data and reports are absent
git commit -m "Build financial data integration and SQL reconciliation system"
git remote add origin https://github.com/YOUR_USERNAME/financial-data-integration.git
git push -u origin main
```

License: MIT.
