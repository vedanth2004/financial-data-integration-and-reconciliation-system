"""Tests against real MySQL, never a SQLite substitute. Isolated runs roll back."""
import os
import uuid
import pytest
from main import run
from pipeline.load import connect, initialize, load_snapshot, reconcile
from pipeline.transform import transform

pytestmark = [pytest.mark.integration,
              pytest.mark.skipif(os.getenv('RUN_INTEGRATION') != '1', reason='Set RUN_INTEGRATION=1 with MySQL/API running')]


def test_end_to_end_repeat(tmp_path):
    first = run(True, tmp_path)
    second = run(False, tmp_path)
    assert first == second
    with connect() as db, db.cursor() as cur:
        cur.execute('SELECT COUNT(*) FROM staging_invoices WHERE run_id=%s', (first['run_id'],))
        assert cur.fetchone()[0] == 10000
        cur.execute('SELECT category,COUNT(*) FROM reconciliation_results WHERE run_id=%s GROUP BY category', (first['run_id'],))
        counts = dict(cur.fetchall())
        assert counts == dict(MATCHED=4550, MULTIPLE_FIELD_MISMATCH=100,
                             MISSING_IN_INTERNAL=50,MISSING_IN_EXTERNAL=50,
                             DUPLICATE_INVOICE=100,INVALID_RECORD=150)
        cur.execute('SELECT COUNT(*) FROM pipeline_runs WHERE run_id=%s', (first['run_id'],))
        assert cur.fetchone()[0] == 1
    for name in ('reconciliation_report','mismatch_report','validation_errors','vendor_summary','reconciliation_summary'):
        assert (tmp_path/f'{name}.csv').stat().st_size > 0


def test_sql_semantics_and_quarantine():
    base = dict(vendor_id='TEST-V', vendor_name='Test Vendor', invoice_date='2025-01-01',
                purchase_amount='100',tax_amount='18',total_amount='118',currency='INR')
    internal = [dict(base,invoice_id=k) for k in ('MATCH','PURCHASE','TAX','TOTAL','MULTI','ONLY-I','DUP','BAD','FX','DATE')]
    external = [dict(base,invoice_id=k) for k in ('MATCH','PURCHASE','TAX','TOTAL','MULTI','ONLY-E','DUP','BAD','FX','DATE')]
    external += [dict(base,invoice_id='DUP',purchase_amount='101',total_amount='119')]
    external[7]['purchase_amount'] = 'invalid'
    external[8]['currency'] = 'USD'
    external[9]['invoice_date'] = '2025-02-01'
    rows = transform(internal,'internal','csv') + transform(external,'external','api')
    run_id = str(uuid.uuid4())
    with connect() as db:
        initialize(db)
        try:
            with db.cursor() as cur:
                cur.execute("INSERT INTO pipeline_runs(run_id,fingerprint,status) VALUES (%s,%s,'RUNNING')",(run_id,'test'))
            load_snapshot(db, run_id, rows)
            # Read-only fixture CTE projects isolated changes for branch coverage.
            # Physical tables and the production ETL retain enforced CHECKs.
            with db.cursor() as cur:
                from config import ROOT
                sql = (ROOT / 'sql/reconciliation.sql').read_text()
                sql = sql.replace('external_invoices e', 'fixture_external e')
                sql = sql.replace('WITH keyed AS (', '''WITH fixture_external AS (
                  SELECT run_id,vendor_id,invoice_id,invoice_date,currency,
                   purchase_amount+IF(invoice_id='PURCHASE',1,0) purchase_amount,
                   tax_amount+IF(invoice_id IN ('TAX','MULTI'),1,0) tax_amount,
                   total_amount+IF(invoice_id IN ('TOTAL','MULTI'),1,0) total_amount
                  FROM external_invoices WHERE run_id=%(run_id)s
                ), keyed AS (''')
                cur.execute(sql, {'run_id':run_id})
            with db.cursor() as cur:
                cur.execute('SELECT invoice_id,category,total_difference FROM reconciliation_results WHERE run_id=%s',(run_id,))
                found = {key:(category,diff) for key,category,diff in cur.fetchall()}
                expected = {'MATCH':'MATCHED','PURCHASE':'PURCHASE_AMOUNT_MISMATCH',
                            'TAX':'TAX_AMOUNT_MISMATCH','TOTAL':'TOTAL_AMOUNT_MISMATCH',
                            'MULTI':'MULTIPLE_FIELD_MISMATCH','ONLY-I':'MISSING_IN_EXTERNAL',
                            'ONLY-E':'MISSING_IN_INTERNAL','DUP':'DUPLICATE_INVOICE','BAD':'INVALID_RECORD',
                            'FX':'MULTIPLE_FIELD_MISMATCH','DATE':'MULTIPLE_FIELD_MISMATCH'}
                assert {k:v[0] for k,v in found.items()} == expected
                assert found['FX'][1] is None
                assert found['MULTI'][1] == -1
                cur.execute('SELECT COUNT(*) FROM staging_invoices WHERE run_id=%s',(run_id,))
                assert cur.fetchone()[0] == len(rows)
        finally:
            db.rollback()


def test_failed_load_rolls_back_and_records_status(tmp_path, monkeypatch):
    import main
    original_load = main.load_snapshot
    original_api = main.read_api
    marker = 'FAIL-' + uuid.uuid4().hex[:12].upper()

    def changed_api(url):
        records = original_api(url)
        records[0] = dict(records[0], invoice_id=marker)
        return records

    def fail_after_load(db, run_id, rows):
        original_load(db, run_id, rows)
        raise RuntimeError(marker)

    monkeypatch.setattr(main, 'read_api', changed_api)
    monkeypatch.setattr(main, 'load_snapshot', fail_after_load)
    with pytest.raises(RuntimeError, match=marker):
        main.run(False, tmp_path)
    with connect() as db, db.cursor() as cur:
        cur.execute('SELECT run_id,status FROM pipeline_runs WHERE error_message=%s', (marker,))
        run_id, status = cur.fetchone()
        assert status == 'FAILED'
        for table in ('staging_invoices','internal_invoices','external_invoices','reconciliation_results'):
            cur.execute(f'SELECT COUNT(*) FROM {table} WHERE run_id=%s', (run_id,))
            assert cur.fetchone()[0] == 0
