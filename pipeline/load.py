"""Transactional snapshot loading; every rejected and duplicate row is retained."""
import json
from contextlib import contextmanager
import mysql.connector
from config import ROOT, database_config
from scripts.generate_data import FIELDS


@contextmanager
def connect():
    connection = mysql.connector.connect(**database_config())
    try:
        yield connection
    finally:
        connection.close()


def initialize(connection):
    with connection.cursor() as cursor:
        for statement in (ROOT / 'sql/schema.sql').read_text().split(';'):
            if statement.strip():
                cursor.execute(statement)
    connection.commit()


def batch(cursor, sql, rows, size=500):
    for offset in range(0, len(rows), size):
        cursor.executemany(sql, rows[offset:offset + size])


def load_snapshot(connection, run_id, rows):
    with connection.cursor() as cur:
        vendors = {r['vendor_id']: r['vendor_name'] for r in rows
                   if r['vendor_id'] and r['vendor_name'] and len(r['vendor_name']) <= 200}
        batch(cur, 'INSERT INTO vendors(vendor_id,vendor_name) VALUES (%s,%s) '
              'ON DUPLICATE KEY UPDATE vendor_name=VALUES(vendor_name)', list(vendors.items()))
        stage = [(run_id,r['source'],r['channel'],r['row_number'],r['vendor_id'] or None,
                  r['invoice_id'] or None,r['invoice_date'],r['currency'] if len(r['currency'])==3 else None,
                  json.dumps(r['raw']),not bool(r['errors']),r['duplicate_count']) for r in rows]
        batch(cur, 'INSERT INTO staging_invoices(run_id,source,channel,source_row,vendor_id,'
              'invoice_id,invoice_date,currency,raw_payload,is_valid,duplicate_count) '
              'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)', stage)
        cur.execute('SELECT staging_id,source,channel,source_row FROM staging_invoices WHERE run_id=%s', (run_id,))
        ids = {(s,c,n): sid for sid,s,c,n in cur.fetchall()}
        errors = []
        for row in rows:
            messages = row['errors'] + (['duplicate composite invoice key: all copies quarantined']
                                       if row['duplicate_count'] > 1 else [])
            errors.extend((ids[(row['source'],row['channel'],row['row_number'])], e) for e in messages)
        batch(cur, 'INSERT INTO validation_errors(staging_id,error_message) VALUES (%s,%s)', errors)
        for source in ('internal', 'external'):
            clean = [(run_id, r['vendor_id'],r['invoice_id'],r['invoice_date'],
                      r['purchase_amount'],r['tax_amount'],r['total_amount'],r['currency'])
                     for r in rows if r['source']==source and not r['errors'] and r['duplicate_count']==1]
            batch(cur, f'INSERT INTO {source}_invoices VALUES (%s,%s,%s,%s,%s,%s,%s,%s)', clean)


def reconcile(connection, run_id):
    with connection.cursor() as cur:
        cur.execute((ROOT / 'sql/reconciliation.sql').read_text(), {'run_id': run_id})
