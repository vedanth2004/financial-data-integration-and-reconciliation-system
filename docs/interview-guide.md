# Interview guide

## Project explanation

I built a financial reconciliation pipeline that compares a company's invoice
snapshot with a simulated external system. Python reads CSV, XML and paginated
JSON, and Pandas standardizes the records. Decimal validation checks amounts
without floating point errors. Every source row is preserved in MySQL, including
invalid rows and conflicting duplicates. Clean rows are loaded transactionally.
MySQL CTEs, joins and CASE expressions classify invoice discrepancies. The
pipeline exports CSV reports and reuses unchanged snapshots on repeat runs.

## Ten technical questions

1. **Why use vendor ID and invoice ID together?** Invoice numbers can repeat
   across vendors. The composite primary key avoids false matches.
2. **Why Decimal instead of float?** Decimal represents cents exactly. Validation
   rejects extra nonzero decimal places; SQL uses DECIMAL(14,2).
3. **How does MySQL compare missing invoices on both sides?** A left join captures
   internal keys and a reverse anti-join captures external-only keys. UNION ALL
   combines these disjoint sets without requiring FULL OUTER JOIN.
4. **What happens to conflicting duplicates?** Every copy remains in staging.
   All rows for that source key are excluded from clean tables, and SQL reports
   one DUPLICATE_INVOICE result for the key. No copy wins arbitrarily.
5. **What makes repeat runs idempotent?** A content fingerprint and contract
   version identify a completed snapshot. A database advisory lock serializes
   loading and a repeat run regenerates reports without inserting more rows.
6. **What if loading fails halfway?** Source rows, errors, clean records and
   reconciliation results share a transaction. Rollback removes partial work,
   while a separately committed run record is updated to FAILED.
7. **How are API failures handled?** Requests uses timeouts and bounded retries
   for GET connection failures, rate limits and transient server errors. Invalid
   pagination or changing totals abort extraction and are logged.
8. **Why can a tax discrepancy be MULTIPLE_FIELD_MISMATCH?** For valid invoices,
   total equals purchase plus tax. A tax correction usually changes total too.
   An isolated wrong total is invalid and quarantined. SQL branches for single
   fields are tested separately with read-only fixture CTEs in a rolled-back
   MySQL test session; database CHECK constraints remain enforced.
9. **Which indexes matter?** Composite run/vendor/invoice primary keys support
   joins; staging has the same lookup prefix. Category and vendor result indexes
   support reports. Validate performance using EXPLAIN on larger datasets.
10. **What would you add for production?** Immutable external snapshot tokens,
    incremental ingestion, migrations, authentication, secret management,
    operational monitoring and business-approved currency/tax policies.

## Four resume bullets

- Built a Python ETL pipeline integrating CSV, XML and a paginated FastAPI JSON
  service with MySQL using a reproducible 5,000-invoice synthetic dataset.
- Implemented SQL reconciliation with CTEs, joins, CASE expressions and composite
  invoice keys to classify mismatches, missing invoices and duplicate records.
- Added Decimal validation, raw-record staging, validation error retention and
  transactional batch loading with repeat-run snapshot reuse.
- Delivered CSV reconciliation reports, Docker Compose services, Pytest coverage
  and GitHub Actions checks for the integration workflow.
