"""Reports contain actual SQL results; Decimal values are written as decimal text."""
import csv
import json
import re
from config import ROOT


def query(connection, sql, run_id):
    with connection.cursor(dictionary=True) as cur:
        cur.execute(sql, {'run_id': run_id})
        columns = cur.column_names
        return list(columns), cur.fetchall()


def write_csv(path, columns, rows):
    with path.open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def reports(connection, run_id, output):
    output.mkdir(parents=True, exist_ok=True)
    queries = {
        'reconciliation_report': 'SELECT * FROM reconciliation_results WHERE run_id=%(run_id)s ORDER BY result_key',
        'mismatch_report': "SELECT * FROM reconciliation_results WHERE run_id=%(run_id)s AND category<>'MATCHED' ORDER BY result_key",
        'validation_errors': 'SELECT s.source,s.channel,s.source_row,s.vendor_id,s.invoice_id,e.error_message,s.raw_payload FROM validation_errors e JOIN staging_invoices s ON e.staging_id=s.staging_id WHERE s.run_id=%(run_id)s ORDER BY s.staging_id,e.error_id',
    }
    text = (ROOT / 'sql/analysis_queries.sql').read_text()
    for block in re.split(r'-- name: ', text)[1:]:
        name, sql = block.split('\n', 1)
        queries[name.strip()] = sql.strip().rstrip(';')
    summary = {'run_id': run_id}
    for name, sql in queries.items():
        columns, rows = query(connection, sql, run_id)
        write_csv(output / f'{name}.csv', columns, rows)
        if name in ('reconciliation_summary','run_metrics'):
            summary[name] = rows
    (output / 'execution_summary.json').write_text(json.dumps(summary, default=str, indent=2), encoding='utf-8')
    return summary
