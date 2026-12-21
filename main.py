"""Run: python main.py --init-db (generate data and start services first)."""
import argparse
import hashlib
import json
import logging
import os
import uuid
from config import DATA_DIR, REPORT_DIR
from pipeline.extract import read_csv, read_xml, read_api
from pipeline.transform import transform
from pipeline.load import connect, initialize, load_snapshot, reconcile
from pipeline.report import reports

log = logging.getLogger(__name__)


def run(init_db=False, output=REPORT_DIR):
    csv_rows = read_csv(DATA_DIR / 'internal.csv')
    xml_rows = read_xml(DATA_DIR / 'internal.xml')
    external = read_api(os.getenv('API_URL', 'http://127.0.0.1:8000'))
    # Version the transformation/reconciliation contract in the fingerprint.
    payload = json.dumps(['contract-v1', csv_rows, xml_rows, external], sort_keys=True)
    fingerprint = hashlib.sha256(payload.encode()).hexdigest()
    internal = transform(csv_rows + xml_rows, 'internal', 'combined')
    for idx, row in enumerate(internal):
        row['channel'] = 'csv' if idx < len(csv_rows) else 'xml'
        row['row_number'] = idx + 1 if idx < len(csv_rows) else idx - len(csv_rows) + 1
    rows = internal + transform(external, 'external', 'api')
    with connect() as db:
        if init_db:
            initialize(db)
        with db.cursor() as cur:
            cur.execute("SELECT GET_LOCK('financial_demo_pipeline', 30)")
            if cur.fetchone()[0] != 1:
                raise RuntimeError('Another pipeline is running')
        run_id = None
        try:
            with db.cursor() as cur:
                cur.execute("SELECT run_id FROM pipeline_runs WHERE fingerprint=%s AND status='COMPLETED' ORDER BY started_at DESC LIMIT 1", (fingerprint,))
                previous = cur.fetchone()
                if previous:
                    db.commit()
                    log.info('Unchanged snapshot: reusing completed run %s', previous[0])
                    return reports(db, previous[0], output)
                run_id = str(uuid.uuid4())
                cur.execute("INSERT INTO pipeline_runs(run_id,fingerprint,status) VALUES (%s,%s,'RUNNING')", (run_id,fingerprint))
            db.commit()
            db.start_transaction()
            load_snapshot(db, run_id, rows)
            reconcile(db, run_id)
            with db.cursor() as cur:
                cur.execute("UPDATE pipeline_runs SET status='COMPLETED',finished_at=CURRENT_TIMESTAMP(6) WHERE run_id=%s", (run_id,))
            db.commit()
            log.info('Completed run %s', run_id)
            return reports(db, run_id, output)
        except Exception as exc:
            db.rollback()
            if run_id:
                with db.cursor() as cur:
                    # Do not mark a committed snapshot failed if only report export failed.
                    cur.execute("UPDATE pipeline_runs SET status='FAILED',error_message=%s,finished_at=CURRENT_TIMESTAMP(6) WHERE run_id=%s AND status='RUNNING'", (str(exc),run_id))
                db.commit()
            log.exception('Pipeline failed')
            raise
        finally:
            with db.cursor() as cur:
                cur.execute("SELECT RELEASE_LOCK('financial_demo_pipeline')")
                cur.fetchone()


if __name__ == '__main__':
    from pathlib import Path
    Path('logs').mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s %(message)s',
                        handlers=[logging.StreamHandler(), logging.FileHandler('logs/pipeline.log', encoding='utf-8')])
    parser = argparse.ArgumentParser()
    parser.add_argument('--init-db', action='store_true')
    args = parser.parse_args()
    print(json.dumps(run(args.init_db), indent=2, default=str))
